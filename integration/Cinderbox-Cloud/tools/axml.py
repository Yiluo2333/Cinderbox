"""Lossless, standard-library-only Android binary XML identity patching.

Existing chunks and string indices are retained.  Only selected attribute value
records and the append-only string pool are rewritten; no Android resources or
Java/managed namespaces are rebuilt.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import hashlib
import struct
from typing import Any


NO_INDEX = 0xFFFFFFFF
RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_CDATA_TYPE = 0x0104
RES_XML_RESOURCE_MAP_TYPE = 0x0180
TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12
SORTED_FLAG = 0x00000001
UTF8_FLAG = 0x00000100
ANDROID_NS = "http://schemas.android.com/apk/res/android"
OLD_PACKAGE = "com.game.cinderbox"
NEW_PACKAGE = "com.sync.cinderbox"
NEW_LABEL = "Cinderbox 云存档版"
NEW_VERSION_NAME = "0.8.1-cloud.8"
NEW_VERSION_CODE = 113008


class BinaryXmlError(ValueError):
    """Malformed or unsupported input, rejected before modifying the caller's data."""


def _u16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _length8(data: bytes, offset: int, end: int) -> tuple[int, int]:
    if offset >= end:
        raise BinaryXmlError("Truncated UTF-8 string length")
    value = data[offset]
    if value & 0x80:
        if offset + 1 >= end:
            raise BinaryXmlError("Truncated extended UTF-8 string length")
        return ((value & 0x7F) << 8) | data[offset + 1], offset + 2
    return value, offset + 1


def _length16(data: bytes, offset: int, end: int) -> tuple[int, int]:
    if offset + 2 > end:
        raise BinaryXmlError("Truncated UTF-16 string length")
    value = _u16(data, offset)
    if value & 0x8000:
        if offset + 4 > end:
            raise BinaryXmlError("Truncated extended UTF-16 string length")
        return ((value & 0x7FFF) << 16) | _u16(data, offset + 2), offset + 4
    return value, offset + 2


def _encode_length8(value: int) -> bytes:
    if not 0 <= value <= 0x7FFF:
        raise BinaryXmlError("String is too long for an Android UTF-8 string pool")
    return bytes([value]) if value < 0x80 else bytes([0x80 | (value >> 8), value & 0xFF])


def _encode_length16(value: int) -> bytes:
    if not 0 <= value <= 0x7FFFFFFF:
        raise BinaryXmlError("String is too long for an Android UTF-16 string pool")
    if value < 0x8000:
        return struct.pack("<H", value)
    return struct.pack("<HH", 0x8000 | (value >> 16), value & 0xFFFF)


def _encode_string(value: str, utf8: bool) -> bytes:
    encoded16 = value.encode("utf-16-le", errors="surrogatepass")
    units = len(encoded16) // 2
    if utf8:
        encoded8 = value.encode("utf-8", errors="surrogatepass")
        return _encode_length8(units) + _encode_length8(len(encoded8)) + encoded8 + b"\0"
    return _encode_length16(units) + encoded16 + b"\0\0"


@dataclass
class Chunk:
    type: int
    header_size: int
    offset: int
    original: bytes
    changed: bytearray | None = None

    @property
    def data(self) -> bytes | bytearray:
        return self.original if self.changed is None else self.changed

    def mutable(self) -> bytearray:
        if self.changed is None:
            self.changed = bytearray(self.original)
        return self.changed


class StringPool:
    def __init__(self, chunk: Chunk):
        raw = chunk.original
        if chunk.header_size < 28:
            raise BinaryXmlError("String-pool header is smaller than 28 bytes")
        count, styles, flags, start, style_start = struct.unpack_from("<IIIII", raw, 8)
        arrays_end = chunk.header_size + (count + styles) * 4
        if styles > count or arrays_end > len(raw) or not arrays_end <= start <= len(raw):
            raise BinaryXmlError("Invalid string-pool counts or string-data offset")
        if start % 4 or (style_start and style_start % 4):
            raise BinaryXmlError("Unaligned string-pool data")
        if style_start and not start <= style_start <= len(raw):
            raise BinaryXmlError("Invalid string-pool style-data offset")
        if styles and not style_start:
            raise BinaryXmlError("Style offsets exist without style data")
        self.chunk = chunk
        self.flags = flags
        self.utf8 = bool(flags & UTF8_FLAG)
        self.original_count = count
        self.style_count = styles
        self.offsets = list(struct.unpack_from(f"<{count}I", raw, chunk.header_size))
        style_array_start = chunk.header_size + count * 4
        self.style_offsets = raw[style_array_start:arrays_end]
        self.gap = raw[arrays_end:start]
        self.string_data = raw[start:style_start or len(raw)]
        self.style_data = raw[style_start:] if style_start else b""
        self.had_style_start = bool(style_start)
        for offset in struct.unpack(f"<{styles}I", self.style_offsets):
            if offset != NO_INDEX and (offset % 4 or offset >= len(self.style_data)):
                raise BinaryXmlError("Style offset lies outside style data")
        self.strings: list[str] = []
        end = len(self.string_data)
        for offset in self.offsets:
            if offset >= end:
                raise BinaryXmlError("String offset lies outside string data")
            try:
                if self.utf8:
                    unit_length, position = _length8(self.string_data, offset, end)
                    byte_length, position = _length8(self.string_data, position, end)
                    if position + byte_length >= end or self.string_data[position + byte_length] != 0:
                        raise BinaryXmlError("Missing UTF-8 string terminator or truncated string")
                    value = self.string_data[position:position + byte_length].decode(
                        "utf-8", errors="surrogatepass")
                    actual_units = len(value.encode("utf-16-le", errors="surrogatepass")) // 2
                    if actual_units != unit_length:
                        raise BinaryXmlError("UTF-8 string's UTF-16 length is inconsistent")
                else:
                    unit_length, position = _length16(self.string_data, offset, end)
                    byte_length = unit_length * 2
                    if position + byte_length + 2 > end or self.string_data[
                            position + byte_length:position + byte_length + 2] != b"\0\0":
                        raise BinaryXmlError("Missing UTF-16 string terminator or truncated string")
                    value = self.string_data[position:position + byte_length].decode(
                        "utf-16-le", errors="surrogatepass")
            except UnicodeError as error:
                raise BinaryXmlError(f"Invalid string-pool encoding: {error}") from error
            self.strings.append(value)
        self._indices: dict[str, int] = {}
        for index, value in enumerate(self.strings):
            self._indices.setdefault(value, index)
        self._appended: list[bytes] = []

    def get(self, index: int, *, nullable: bool = False) -> str | None:
        if nullable and index == NO_INDEX:
            return None
        if not 0 <= index < len(self.strings):
            raise BinaryXmlError(f"Invalid string index {index:#x}")
        return self.strings[index]

    def intern(self, value: str) -> int:
        if value in self._indices:
            return self._indices[value]
        encoded = _encode_string(value, self.utf8)
        index = len(self.strings)
        self.strings.append(value)
        self._appended.append(encoded)
        self._indices[value] = index
        return index

    def to_bytes(self) -> bytes:
        if not self._appended:
            return self.chunk.original
        offsets = list(self.offsets)
        data = bytearray(self.string_data)
        for encoded in self._appended:
            offsets.append(len(data))
            data.extend(encoded)
        data.extend(b"\0" * (-len(data) % 4))
        start = self.chunk.header_size + len(offsets) * 4 + len(self.style_offsets) + len(self.gap)
        style_start = start + len(data) if self.had_style_start else 0
        header = bytearray(self.chunk.original[:self.chunk.header_size])
        size = start + len(data) + len(self.style_data)
        # Appending may invalidate the original lexical ordering. Original indices stay fixed.
        struct.pack_into("<I", header, 4, size)
        struct.pack_into("<IIIII", header, 8, len(offsets), self.style_count,
                         self.flags & ~SORTED_FLAG, start, style_start)
        return (bytes(header) + struct.pack(f"<{len(offsets)}I", *offsets) +
                self.style_offsets + self.gap + bytes(data) + self.style_data)


@dataclass
class Attribute:
    document: BinaryXmlDocument
    chunk: Chunk
    offset: int
    index: int
    size: int

    @property
    def namespace_index(self) -> int:
        return _u32(self.chunk.data, self.offset)

    @property
    def name_index(self) -> int:
        return _u32(self.chunk.data, self.offset + 4)

    @property
    def raw_index(self) -> int:
        return _u32(self.chunk.data, self.offset + 8)

    @property
    def data_type(self) -> int:
        return self.chunk.data[self.offset + 15]

    @property
    def data(self) -> int:
        return _u32(self.chunk.data, self.offset + 16)

    @property
    def namespace(self) -> str | None:
        return self.document.pool.get(self.namespace_index, nullable=True)

    @property
    def name(self) -> str:
        return self.document.pool.get(self.name_index)  # type: ignore[return-value]

    @property
    def resource_id(self) -> int | None:
        ids = self.document.resource_ids
        return ids[self.name_index] if self.name_index < len(ids) else None

    @property
    def raw_value(self) -> str | None:
        return self.document.pool.get(self.raw_index, nullable=True)

    @property
    def value(self) -> Any:
        if self.data_type == TYPE_STRING:
            return self.document.pool.get(self.data)
        if self.data_type == TYPE_REFERENCE:
            return f"@0x{self.data:08x}"
        if self.data_type == 0x02:
            return f"?0x{self.data:08x}"
        if self.data_type == TYPE_INT_BOOLEAN:
            return bool(self.data)
        if self.data_type == TYPE_INT_DEC:
            return self.data if self.data < 0x80000000 else self.data - 0x100000000
        if self.data_type == 0x04:
            return struct.unpack("<f", struct.pack("<I", self.data))[0]
        return self.data

    def set_string(self, value: str) -> None:
        index = self.document.pool.intern(value)
        data = self.chunk.mutable()
        struct.pack_into("<I", data, self.offset + 8, index)
        data[self.offset + 15] = TYPE_STRING
        struct.pack_into("<I", data, self.offset + 16, index)

    def set_integer(self, value: int) -> None:
        if not 0 <= value <= 0xFFFFFFFF:
            raise BinaryXmlError("Integer attribute is outside uint32 range")
        data = self.chunk.mutable()
        struct.pack_into("<I", data, self.offset + 8, NO_INDEX)
        data[self.offset + 15] = TYPE_INT_DEC
        struct.pack_into("<I", data, self.offset + 16, value)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "namespace": self.namespace,
            "qualified_name": ("android:" + self.name if self.namespace == ANDROID_NS else self.name),
            "resource_id": self.resource_id, "data_type": self.data_type,
            "value": self.value, "raw_value": self.raw_value, "data": self.data,
            "name_index": self.name_index, "namespace_index": self.namespace_index,
            "raw_index": self.raw_index, "index": self.index,
        }


@dataclass
class Element:
    tag: str
    namespace: str | None
    path: str
    line: int
    chunk_index: int
    name_index: int
    namespace_index: int
    attributes: list[Attribute]
    children: list[Element] = field(default_factory=list)
    cdata: list[str] = field(default_factory=list)

    def attribute(self, name: str, namespace: str | None = ANDROID_NS, *,
                  required: bool = False) -> Attribute | None:
        matches = [attr for attr in self.attributes if attr.name == name and attr.namespace == namespace]
        if len(matches) > 1 or (required and len(matches) != 1):
            raise BinaryXmlError(f"Expected one {name!r} attribute at {self.path}, found {len(matches)}")
        return matches[0] if matches else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "tag": self.tag, "namespace": self.namespace, "path": self.path,
            "line": self.line, "chunk_index": self.chunk_index,
            "attributes": [attr.as_dict() for attr in self.attributes],
            "children": [child.as_dict() for child in self.children],
            "cdata": list(self.cdata),
        }


class BinaryXmlDocument:
    """Parsed AXML with byte-exact no-op serialization and append-only values."""

    @classmethod
    def parse(cls, data: bytes) -> BinaryXmlDocument:
        if not isinstance(data, bytes):
            raise TypeError("Binary XML input must be bytes")
        if len(data) < 8:
            raise BinaryXmlError("Truncated XML header")
        root_type, header_size, total_size = struct.unpack_from("<HHI", data)
        if root_type != RES_XML_TYPE or not 8 <= header_size <= len(data) or total_size != len(data):
            raise BinaryXmlError("Not a complete Android binary XML document")
        result = cls()
        result.original = data
        result.header = data[:header_size]
        result.chunks: list[Chunk] = []
        result.resource_ids: list[int] = []
        result.nodes: list[Element] = []
        position = header_size
        while position < total_size:
            if position + 8 > total_size:
                raise BinaryXmlError("Truncated chunk header")
            kind, chunk_header, size = struct.unpack_from("<HHI", data, position)
            if chunk_header < 8 or size < chunk_header or size > total_size - position:
                raise BinaryXmlError(f"Invalid XML chunk at {position:#x}")
            result.chunks.append(Chunk(kind, chunk_header, position, data[position:position + size]))
            position += size
        pools = [chunk for chunk in result.chunks if chunk.type == RES_STRING_POOL_TYPE]
        if len(pools) != 1:
            raise BinaryXmlError(f"Expected one XML string pool, found {len(pools)}")
        result.pool = StringPool(pools[0])
        maps = [chunk for chunk in result.chunks if chunk.type == RES_XML_RESOURCE_MAP_TYPE]
        if len(maps) > 1:
            raise BinaryXmlError("Multiple XML resource maps")
        if maps:
            resource_map = maps[0]
            size = len(resource_map.original) - resource_map.header_size
            if size % 4:
                raise BinaryXmlError("Resource map length is not a multiple of four")
            result.resource_ids = list(struct.unpack_from(
                f"<{size // 4}I", resource_map.original, resource_map.header_size))
            if len(result.resource_ids) > len(result.pool.strings):
                raise BinaryXmlError("Resource map has more entries than the string pool")
        result._parse_nodes()
        return result

    def _parse_nodes(self) -> None:
        stack: list[Element] = []
        namespaces: list[tuple[int, int]] = []
        counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        roots: list[Element] = []
        for chunk_index, chunk in enumerate(self.chunks):
            if chunk.type not in {RES_XML_START_NAMESPACE_TYPE, RES_XML_END_NAMESPACE_TYPE,
                                  RES_XML_START_ELEMENT_TYPE, RES_XML_END_ELEMENT_TYPE, RES_XML_CDATA_TYPE}:
                continue
            raw = chunk.original
            if chunk.header_size < 16:
                raise BinaryXmlError("XML node header is smaller than 16 bytes")
            self.pool.get(_u32(raw, 12), nullable=True)  # Validate comment reference.
            start = chunk.header_size
            if chunk.type in {RES_XML_START_NAMESPACE_TYPE, RES_XML_END_NAMESPACE_TYPE}:
                if start + 8 > len(raw):
                    raise BinaryXmlError("Truncated namespace node")
                prefix, uri = struct.unpack_from("<II", raw, start)
                self.pool.get(prefix, nullable=True)
                self.pool.get(uri)
                pair = (prefix, uri)
                if chunk.type == RES_XML_START_NAMESPACE_TYPE:
                    namespaces.append(pair)
                elif not namespaces or namespaces.pop() != pair:
                    raise BinaryXmlError("Unbalanced XML namespace nodes")
                continue
            if chunk.type == RES_XML_CDATA_TYPE:
                if not stack or start + 12 > len(raw):
                    raise BinaryXmlError("Invalid CDATA node")
                stack[-1].cdata.append(self.pool.get(_u32(raw, start)))
                value_size = _u16(raw, start + 4)
                if value_size < 8 or start + 4 + value_size > len(raw):
                    raise BinaryXmlError("Invalid CDATA typed value")
                if raw[start + 7] == TYPE_STRING:
                    self.pool.get(_u32(raw, start + 8))
                continue
            if start + 8 > len(raw):
                raise BinaryXmlError("Truncated element node")
            namespace_index, name_index = struct.unpack_from("<II", raw, start)
            namespace = self.pool.get(namespace_index, nullable=True)
            name = self.pool.get(name_index)
            if chunk.type == RES_XML_END_ELEMENT_TYPE:
                if not stack or (stack[-1].namespace_index, stack[-1].name_index) != (namespace_index, name_index):
                    raise BinaryXmlError("Unbalanced XML element nodes")
                stack.pop()
                continue
            if start + 20 > len(raw):
                raise BinaryXmlError("Truncated start-element attribute header")
            attr_start, attr_size, attr_count, id_index, class_index, style_index = struct.unpack_from(
                "<HHHHHH", raw, start + 8)
            if attr_start < 20 or attr_size < 20 or start + attr_start + attr_count * attr_size > len(raw):
                raise BinaryXmlError("Invalid start-element attribute bounds")
            if any(index > attr_count for index in (id_index, class_index, style_index)):
                raise BinaryXmlError("Invalid special attribute index")
            attributes = []
            seen = set()
            for index in range(attr_count):
                offset = start + attr_start + index * attr_size
                attr = Attribute(self, chunk, offset, index, attr_size)
                key = (attr.namespace, attr.name)
                if key in seen:
                    raise BinaryXmlError(f"Duplicate attribute {attr.name!r}")
                seen.add(key)
                attr.raw_value
                value_size = _u16(raw, offset + 12)
                if value_size < 8 or value_size > attr_size - 12:
                    raise BinaryXmlError("Invalid attribute typed-value size")
                if attr.data_type == TYPE_STRING:
                    self.pool.get(attr.data)
                attributes.append(attr)
            parent_path = stack[-1].path if stack else ""
            counts[parent_path][name] += 1
            path = (f"{parent_path}/{name}[{counts[parent_path][name]}]" if stack else f"/{name}")
            element = Element(name, namespace, path, _u32(raw, 8), chunk_index, name_index,
                              namespace_index, attributes)
            self.nodes.append(element)
            if stack:
                stack[-1].children.append(element)
            else:
                roots.append(element)
            stack.append(element)
        if stack or namespaces or len(roots) != 1:
            raise BinaryXmlError("XML must have one root and balanced element/namespace nodes")
        self.root = roots[0]

    @property
    def package(self) -> str | None:
        attr = self.root.attribute("package", None)
        return str(attr.value) if attr is not None else None

    def to_bytes(self) -> bytes:
        parts = [self.pool.to_bytes() if chunk is self.pool.chunk else bytes(chunk.data)
                 for chunk in self.chunks]
        header = bytearray(self.header)
        struct.pack_into("<I", header, 4, len(header) + sum(map(len, parts)))
        return bytes(header) + b"".join(parts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "package": self.package, "root": self.root.as_dict(),
            "nodes": [node.as_dict() for node in self.nodes],
            "strings": list(self.pool.strings), "utf8": self.pool.utf8,
            "resource_ids": list(self.resource_ids),
            "chunks": [{"index": index, "type": chunk.type, "offset": chunk.offset,
                        "header_size": chunk.header_size, "size": len(chunk.original),
                        "sha256": hashlib.sha256(chunk.original).hexdigest()}
                       for index, chunk in enumerate(self.chunks)],
        }


def parse_manifest(data: bytes) -> dict[str, Any]:
    """Return a JSON-friendly tree plus flat node/attribute and chunk metadata."""
    return BinaryXmlDocument.parse(data).as_dict()


_CLASS_ATTRIBUTES = {
    "application": ("name", "backupAgent", "manageSpaceActivity", "appComponentFactory", "zygotePreloadName"),
    "activity": ("name", "parentActivityName"),
    "activity-alias": ("name", "targetActivity", "parentActivityName"),
    "service": ("name",), "receiver": ("name",),
    "provider": ("name",), "instrumentation": ("name",),
}


def resolve_class_name(value: str, package: str) -> str:
    """Match Android's manifest class-name qualification rules."""
    if not value:
        return value
    if value.startswith("."):
        return package + value
    return value if "." in value else package + "." + value


def _component_identities(document: BinaryXmlDocument, package: str) -> list[dict[str, str]]:
    result = []
    for node in document.nodes:
        for name in _CLASS_ATTRIBUTES.get(node.tag, ()):
            attr = node.attribute(name)
            if attr is None:
                continue
            if attr.data_type != TYPE_STRING:
                raise BinaryXmlError(f"Cannot preserve unresolved class reference at {node.path}/@{name}")
            result.append({"path": node.path, "attribute": name, "value": attr.value,
                           "resolved": resolve_class_name(attr.value, package)})
    return result


def _rebind_owned(value: str) -> str:
    if value == OLD_PACKAGE or value.startswith(OLD_PACKAGE + "."):
        return NEW_PACKAGE + value[len(OLD_PACKAGE):]
    return value


def patch_manifest(data: bytes) -> tuple[bytes, dict[str, Any]]:
    """Patch the Cinderbox package identity without rebuilding resources.

    The operation is idempotent. Unknown package identities, ambiguous required
    structure and unresolved relative class references fail closed.
    """
    document = BinaryXmlDocument.parse(data)
    if document.root.tag != "manifest" or document.root.namespace is not None:
        raise BinaryXmlError("Expected an unqualified manifest root")
    package_attr = document.root.attribute("package", None, required=True)
    if package_attr.data_type != TYPE_STRING or package_attr.value not in {OLD_PACKAGE, NEW_PACKAGE}:
        raise BinaryXmlError(f"Unsupported manifest package: {package_attr.value!r}")
    old_package = package_attr.value
    applications = [node for node in document.root.children if node.tag == "application"]
    if len(applications) != 1:
        raise BinaryXmlError(f"Expected one application node, found {len(applications)}")
    application = applications[0]
    version_code = document.root.attribute("versionCode", required=True)
    version_name = document.root.attribute("versionName", required=True)
    application_label = application.attribute("label", required=True)
    before_components = _component_identities(document, old_package)
    old_version = {"code": version_code.value, "name": version_name.value}
    old_label = application_label.value
    planned: dict[tuple[int, int], tuple[Element, Attribute, str | int, str]] = {}

    def plan(node: Element, attr: Attribute | None, value: str | int, reason: str) -> None:
        if attr is None:
            return
        desired_type = TYPE_STRING if isinstance(value, str) else TYPE_INT_DEC
        if attr.data_type == desired_type and attr.value == value:
            return
        key = (node.chunk_index, attr.index)
        if key in planned and planned[key][2] != value:
            raise BinaryXmlError(f"Conflicting planned changes at {node.path}/@{attr.name}")
        planned[key] = (node, attr, value, reason)

    plan(document.root, package_attr, NEW_PACKAGE, "package identity")
    plan(document.root, version_code, NEW_VERSION_CODE, "cloud build version code")
    plan(document.root, version_name, NEW_VERSION_NAME, "cloud build version name")
    plan(application, application_label, NEW_LABEL, "application display label")
    permission_tags = {"permission", "permission-group", "permission-tree", "uses-permission",
                       "uses-permission-sdk-23", "uses-permission-sdk-m"}
    for node in document.nodes:
        # Relative Java classes would otherwise resolve against the new package.
        for name in _CLASS_ATTRIBUTES.get(node.tag, ()):
            attr = node.attribute(name)
            if attr is not None:
                resolved = resolve_class_name(attr.value, old_package)
                if resolved != attr.value:
                    plan(node, attr, resolved, "preserve original Java class resolution")
        if node.tag in {"activity", "activity-alias"} and node in application.children:
            plan(node, node.attribute("label"), NEW_LABEL, "activity display label")
        identity_attrs = [node.attribute(name) for name in
                          ("permission", "readPermission", "writePermission", "permissionGroup", "taskAffinity")]
        if node.tag in permission_tags:
            identity_attrs.append(node.attribute("name"))
        if node.tag == "instrumentation":
            identity_attrs.append(node.attribute("targetPackage"))
        if node is document.root:
            identity_attrs.append(node.attribute("sharedUserId"))
        if node.tag == "original-package":
            identity_attrs.extend([node.attribute("name"), node.attribute("name", None)])
        for attr in identity_attrs:
            if attr is not None and attr.data_type == TYPE_STRING:
                value = _rebind_owned(attr.value)
                if value != attr.value:
                    plan(node, attr, value, "package-owned permission or identity")
        if node.tag == "provider":
            attr = node.attribute("authorities")
            if attr is not None and attr.data_type == TYPE_STRING:
                value = ";".join(_rebind_owned(part) for part in attr.value.split(";"))
                if value != attr.value:
                    plan(node, attr, value, "package-owned provider authority")
    changes = []
    for key in sorted(planned):
        node, attr, value, reason = planned[key]
        before = attr.as_dict()
        if isinstance(value, str):
            attr.set_string(value)
        else:
            attr.set_integer(value)
        changes.append({
            "path": node.path, "tag": node.tag, "attribute": attr.name,
            "namespace": attr.namespace, "reason": reason,
            "before": before, "after": attr.as_dict(),
        })
    output = document.to_bytes()
    verified = BinaryXmlDocument.parse(output)
    after_components = _component_identities(verified, NEW_PACKAGE)
    before_resolution = [(item["path"], item["attribute"], item["resolved"]) for item in before_components]
    after_resolution = [(item["path"], item["attribute"], item["resolved"]) for item in after_components]
    if before_resolution != after_resolution:
        raise BinaryXmlError("Patch changed Java component resolution")
    if verified.package != NEW_PACKAGE:
        raise BinaryXmlError("Patch failed its package-identity read-back")
    report = {
        "old_package": old_package, "new_package": NEW_PACKAGE,
        "old_version": old_version,
        "new_version": {"code": NEW_VERSION_CODE, "name": NEW_VERSION_NAME},
        "old_label": old_label, "new_label": NEW_LABEL,
        "change_count": len(changes), "changes": changes,
        "appended_strings": document.pool.strings[document.pool.original_count:],
        "original_string_count": document.pool.original_count,
        "component_resolution_preserved": True,
        "components_before": before_components, "components_after": after_components,
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "output_sha256": hashlib.sha256(output).hexdigest(),
        "input_bytes": len(data), "output_bytes": len(output),
    }
    return output, report
