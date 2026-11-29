"""Binary-format and original-APK regression checks for axml.py.

Run with: python -m unittest discover -s tools -p test_axml.py -v
The original-APK tests skip when the distribution input is not available.
"""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import struct
import unittest
import zipfile

import axml


SOURCE = Path(__file__).resolve().parents[2] / "Cinderbox-v0.8.1.apk"
SOURCE_SHA256 = "3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b"


def _pool(values: list[str], utf8: bool, *, styles: bool = False) -> bytes:
    """Build independent binary fixtures, including header extension and padding."""
    def length8(value: int) -> bytes:
        return bytes((value,)) if value < 128 else bytes((128 | (value >> 8), value & 255))

    def length16(value: int) -> bytes:
        return struct.pack("<H", value) if value < 32768 else struct.pack(
            "<HH", 32768 | (value >> 16), value & 65535)

    body = bytearray()
    offsets = []
    for value in values:
        offsets.append(len(body))
        utf16 = value.encode("utf-16-le")
        if utf8:
            utf = value.encode("utf-8")
            body.extend(length8(len(utf16) // 2) + length8(len(utf)) + utf + b"\0")
        else:
            body.extend(length16(len(utf16) // 2) + utf16 + b"\0\0")
    body.extend(b"\0" * (-len(body) % 4))
    header_size = 32
    style_count = 1 if styles else 0
    gap = b"GAP!"
    string_start = header_size + 4 * (len(values) + style_count) + len(gap)
    style_data = struct.pack("<IIIIII", 0, 0, 3, axml.NO_INDEX, axml.NO_INDEX, axml.NO_INDEX) if styles else b""
    style_start = string_start + len(body) if styles else 0
    size = string_start + len(body) + len(style_data)
    header = struct.pack("<HHIIIIII", 1, header_size, size, len(values), style_count,
                         (axml.UTF8_FLAG if utf8 else 0) | axml.SORTED_FLAG, string_start, style_start)
    return (header + b"EXT!" + struct.pack(f"<{len(offsets)}I", *offsets) +
            (struct.pack("<I", 0) if styles else b"") + gap + body + style_data)


def _fixture(*, utf8: bool = False, styles: bool = False,
             package: str = axml.OLD_PACKAGE, missing_version_name: bool = False,
             missing_label: bool = False, duplicate_package: bool = False,
             extra_permissions: tuple[str, ...] = ()) -> bytes:
    values = [
        "versionCode", "versionName", "name", "label", "authorities", "value",
        axml.ANDROID_NS, "android", "manifest", "package", "application", "activity",
        "service", "provider", "permission", "uses-permission", "meta-data",
        package, "0.8.1", ".App", ".LauncherActivity", "SyncService",
        "androidx.startup.InitializationProvider",
        axml.OLD_PACKAGE + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION",
        axml.OLD_PACKAGE + ".a;external.provider;" + axml.OLD_PACKAGE + ".b",
        axml.OLD_PACKAGE + ".metadata", *extra_permissions, "text", "document payload: 火🔥",
    ]
    ix = {value: index for index, value in enumerate(values)}

    def node(kind: int, body: bytes, header_size: int = 16) -> bytes:
        return struct.pack("<HHIII", kind, header_size, header_size + len(body), 7, axml.NO_INDEX) + body

    def attr(name: str, value: str | int, kind: int = axml.TYPE_STRING, android: bool = True) -> bytes:
        raw = ix[value] if kind == axml.TYPE_STRING else axml.NO_INDEX
        data = ix[value] if kind == axml.TYPE_STRING else value
        return struct.pack("<IIIHBBI", ix[axml.ANDROID_NS] if android else axml.NO_INDEX,
                           ix[name], raw, 8, 0, kind, data)

    def start(name: str, attrs: list[bytes]) -> bytes:
        return node(0x102, struct.pack("<IIHHHHHH", axml.NO_INDEX, ix[name], 20, 20,
                                      len(attrs), 0, 0, 0) + b"".join(attrs))

    def end(name: str) -> bytes:
        return node(0x103, struct.pack("<II", axml.NO_INDEX, ix[name]))

    def leaf(name: str, attrs: list[bytes]) -> bytes:
        return start(name, attrs) + end(name)

    attrs = [attr("versionCode", 113, axml.TYPE_INT_DEC), attr("package", package, android=False)]
    if not missing_version_name:
        attrs.insert(1, attr("versionName", "0.8.1"))
    if duplicate_package:
        attrs.append(attr("package", package, android=False))
    permission = axml.OLD_PACKAGE + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
    application_attrs = [attr("name", ".App")]
    if not missing_label:
        application_attrs.append(attr("label", 0x7F0F0021, axml.TYPE_REFERENCE))
    resource_ids = [0x0101021B, 0x0101021C, 0x01010003, 0x01010001, 0x01010018, 0x01010024]
    resource_map = struct.pack("<HHI", 0x180, 8, 8 + 4 * len(resource_ids)) + struct.pack("<6I", *resource_ids)
    unknown = struct.pack("<HHI", 0x7777, 12, 20) + b"hdr!unknown!"
    namespace = struct.pack("<II", ix["android"], ix[axml.ANDROID_NS])
    payload = (
        _pool(values, utf8, styles=styles) + resource_map + node(0x100, namespace) +
        start("manifest", attrs) +
        leaf("permission", [attr("name", permission)]) +
        leaf("uses-permission", [attr("name", permission)]) +
        b"".join(leaf("uses-permission", [attr("name", item)]) for item in extra_permissions) +
        start("application", application_attrs) + unknown +
        leaf("activity", [attr("name", ".LauncherActivity"),
                          attr("label", 0x7F0F0021, axml.TYPE_REFERENCE)]) +
        leaf("service", [attr("name", "SyncService")]) +
        leaf("provider", [attr("name", "androidx.startup.InitializationProvider"),
                          attr("authorities", values[24])]) +
        leaf("meta-data", [attr("name", axml.OLD_PACKAGE + ".metadata"),
                           attr("value", package)]) +
        start("text", []) + node(0x104, struct.pack("<IHBBI", ix[values[-1]], 8, 0,
                                                     axml.TYPE_STRING, ix[values[-1]])) + end("text") +
        end("application") + end("manifest") + node(0x101, namespace)
    )
    return struct.pack("<HHI", 3, 12, len(payload) + 12) + b"ROOT" + payload


class BinaryXmlTests(unittest.TestCase):
    def test_utf8_and_utf16_roundtrip_and_patch(self):
        for utf8 in (False, True):
            with self.subTest(utf8=utf8):
                original = _fixture(utf8=utf8, styles=True)
                before = axml.BinaryXmlDocument.parse(original)
                self.assertEqual(before.to_bytes(), original)
                patched, report = axml.patch_manifest(original)
                after = axml.BinaryXmlDocument.parse(patched)
                self.assertEqual(after.package, axml.NEW_PACKAGE)
                self.assertEqual(after.root.attribute("versionCode").value, 113008)
                self.assertEqual(after.root.attribute("versionName").value, "0.8.1-cloud.8")
                self.assertEqual(report["new_version"], {"code": 113008, "name": "0.8.1-cloud.8"})
                self.assertEqual(after.pool.utf8, utf8)
                self.assertEqual(after.header[8:], b"ROOT")
                self.assertEqual(after.pool.chunk.original[28:32], b"EXT!")
                self.assertEqual(after.pool.gap, before.pool.gap)
                self.assertEqual(after.pool.style_offsets, before.pool.style_offsets)
                self.assertEqual(after.pool.style_data, before.pool.style_data)
                self.assertTrue(after.pool.string_data.startswith(before.pool.string_data))
                self.assertEqual(after.pool.strings[:len(before.pool.strings)], before.pool.strings)
                self.assertFalse(after.pool.flags & axml.SORTED_FLAG)
                self.assertTrue(report["component_resolution_preserved"])
                self.assertEqual([item["resolved"] for item in report["components_before"]],
                                 [item["resolved"] for item in report["components_after"]])
                metadata = next(node for node in after.nodes if node.tag == "meta-data")
                self.assertEqual(metadata.attribute("value").value, axml.OLD_PACKAGE)
                self.assertEqual(metadata.attribute("name").value, axml.OLD_PACKAGE + ".metadata")
                provider = next(node for node in after.nodes if node.tag == "provider")
                self.assertEqual(provider.attribute("authorities").value,
                                 axml.NEW_PACKAGE + ".a;external.provider;" + axml.NEW_PACKAGE + ".b")
                self.assertEqual(next(node for node in after.nodes if node.tag == "text").cdata,
                                 ["document payload: 火🔥"])
                old_unknown = next(chunk.original for chunk in before.chunks if chunk.type == 0x7777)
                self.assertEqual(next(chunk.original for chunk in after.chunks if chunk.type == 0x7777), old_unknown)
                self.assertEqual(axml.patch_manifest(patched)[0], patched)
                self.assertEqual(axml.patch_manifest(patched)[1]["change_count"], 0)

    def test_extended_lengths_and_non_bmp_strings(self):
        for utf8, long_value in ((True, "火🔥" * 100), (False, "a" * 32768 + "🔥")):
            with self.subTest(utf8=utf8):
                values = ["manifest", long_value]
                pool = _pool(values, utf8)
                body = (struct.pack("<HHIII", 0x102, 16, 36, 1, axml.NO_INDEX) +
                        struct.pack("<IIHHHHHH", axml.NO_INDEX, 0, 20, 20, 0, 0, 0, 0) +
                        struct.pack("<HHIIIII", 0x103, 16, 24, 1, axml.NO_INDEX, axml.NO_INDEX, 0))
                data = struct.pack("<HHI", 3, 8, 8 + len(pool) + len(body)) + pool + body
                document = axml.BinaryXmlDocument.parse(data)
                self.assertEqual(document.pool.strings, values)
                self.assertEqual(document.to_bytes(), data)
                index = document.pool.intern(long_value + "尾")
                rebuilt = axml.BinaryXmlDocument.parse(document.to_bytes())
                self.assertEqual(rebuilt.pool.strings[index], long_value + "尾")

    def test_rejects_missing_or_ambiguous_required_structure(self):
        inputs = [_fixture(missing_version_name=True), _fixture(missing_label=True),
                  _fixture(duplicate_package=True), _fixture(package="other.package")]
        for data in inputs:
            with self.subTest(sha=hashlib.sha256(data).hexdigest()):
                with self.assertRaises(axml.BinaryXmlError):
                    axml.patch_manifest(data)

    def test_rejects_truncation_and_invalid_bounds(self):
        original = _fixture(utf8=True)
        variants = [b"", original[:7], original[:-1]]
        bad_chunk = bytearray(original)
        struct.pack_into("<I", bad_chunk, 12 + 4, 0)
        variants.append(bytes(bad_chunk))
        bad_pool = bytearray(original)
        struct.pack_into("<I", bad_pool, 12 + 8, 0xFFFFFFFF)
        variants.append(bytes(bad_pool))
        document = axml.BinaryXmlDocument.parse(original)
        chunk = document.chunks[document.root.chunk_index]
        bad_attr = bytearray(original)
        struct.pack_into("<I", bad_attr, chunk.offset + document.root.attributes[0].offset + 8, 0xFFFFFFFE)
        variants.append(bytes(bad_attr))
        for data in variants:
            with self.subTest(length=len(data)):
                with self.assertRaises(axml.BinaryXmlError):
                    axml.BinaryXmlDocument.parse(data)

    @unittest.skipUnless(SOURCE.is_file(), "Original Cinderbox APK is not present")
    def test_original_apk_exact_eleven_changes_and_no_collateral_edits(self):
        with SOURCE.open("rb") as source:
            self.assertEqual(hashlib.file_digest(source, "sha256").hexdigest(), SOURCE_SHA256)
        with zipfile.ZipFile(SOURCE) as archive:
            original = archive.read("AndroidManifest.xml")
        before = axml.BinaryXmlDocument.parse(original)
        self.assertEqual(before.to_bytes(), original)
        patched, report = axml.patch_manifest(original)
        after = axml.BinaryXmlDocument.parse(patched)
        self.assertEqual(report["change_count"], 11)
        self.assertEqual(Counter(item["attribute"] for item in report["changes"]),
                         Counter({"package": 1, "versionCode": 1, "versionName": 1,
                                  "name": 2, "label": 3, "authorities": 3}))
        self.assertEqual(len(report["appended_strings"]), 7)
        self.assertEqual(after.package, axml.NEW_PACKAGE)
        self.assertEqual(after.root.attribute("versionCode").value, 113008)
        self.assertEqual(after.root.attribute("versionName").value, "0.8.1-cloud.8")
        labels = [attr.value for node in after.nodes for attr in node.attributes if attr.name == "label"]
        self.assertEqual(labels, [axml.NEW_LABEL] * 3)
        self.assertEqual([node.tag for node in before.nodes], [node.tag for node in after.nodes])
        self.assertEqual(before.resource_ids, after.resource_ids)
        self.assertEqual(after.pool.strings[:len(before.pool.strings)], before.pool.strings)
        self.assertTrue(after.pool.string_data.startswith(before.pool.string_data))
        self.assertEqual(report["components_before"], report["components_after"])
        expected_keys = {(item["path"], item["attribute"]) for item in report["changes"]}
        observed_keys = set()
        for first_node, second_node in zip(before.nodes, after.nodes, strict=True):
            self.assertEqual(first_node.path, second_node.path)
            self.assertEqual(len(first_node.attributes), len(second_node.attributes))
            for first, second in zip(first_node.attributes, second_node.attributes, strict=True):
                self.assertEqual((first.name, first.namespace, first.name_index, first.namespace_index, first.resource_id),
                                 (second.name, second.namespace, second.name_index, second.namespace_index, second.resource_id))
                if first.as_dict() != second.as_dict():
                    observed_keys.add((first_node.path, first.name))
        self.assertEqual(observed_keys, expected_keys)
        # Compare every original byte outside the pool and the changed raw/type/data fields.
        self.assertEqual(len(before.chunks), len(after.chunks))
        for first, second in zip(before.chunks, after.chunks, strict=True):
            self.assertEqual((first.type, first.header_size), (second.type, second.header_size))
            if first.type == axml.RES_STRING_POOL_TYPE:
                continue
            old_bytes, new_bytes = bytearray(first.original), bytearray(second.original)
            if first.type == axml.RES_XML_START_ELEMENT_TYPE:
                node = next(node for node in before.nodes if before.chunks[node.chunk_index] is first)
                for attr in node.attributes:
                    if (node.path, attr.name) in expected_keys:
                        for offset, count in ((attr.offset + 8, 4), (attr.offset + 15, 5)):
                            old_bytes[offset:offset + count] = b"\0" * count
                            new_bytes[offset:offset + count] = b"\0" * count
            self.assertEqual(old_bytes, new_bytes)
        self.assertEqual(axml.patch_manifest(patched)[0], patched)
        self.assertEqual(axml.patch_manifest(patched)[1]["change_count"], 0)
        parsed = axml.parse_manifest(patched)
        self.assertEqual(parsed["package"], axml.NEW_PACKAGE)
        self.assertEqual(len(parsed["nodes"]), len(after.nodes))


if __name__ == "__main__":
    unittest.main()
