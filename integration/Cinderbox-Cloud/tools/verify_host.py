"""Fail-closed, read-only comparison for the renamed Cinderbox host APK.

Usage: python verify_host.py SOURCE.apk TARGET.apk [--baseline]
JSON is written to stdout; exit status is 0 only when every check passes.
Baseline mode requires original identity and identical non-signature payloads.
No APK, extracted assembly, or report file is written by this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from collections import Counter
from pathlib import Path

SOURCE_APK_SHA256 = "3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b"
SOURCE_NATIVE_SHA256 = "0736fd270ffba20d4b1a458276def7e25b1cc4c778f90451d1116b953b5df02b"
SOURCE_PACKAGE = "com.game.cinderbox"
TARGET_PACKAGE = "com.sync.cinderbox"
NATIVE_MEMBER = "lib/arm64-v8a/libxamarin-app.so"
STORE_MEMBER = "lib/arm64-v8a/libassembly-store.so"
NATIVE_STRING_OFFSET = 0x106BBB
APPLICATION_CONFIG_ADDRESS = 0x167F28
APPLICATION_CONFIG_SIZE = 88
APPLICATION_CONFIG_PACKAGE_FIELD_OFFSET = 0x48
STORE_VERSION = 0x80010003
STORE_ENTRY_COUNT = 257
SIGNATURE_NAME = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC)|SIG-[^/]+)", re.I)


class VerificationError(ValueError):
    """Input violates the pinned artifact or binary format contract."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_slice(data: bytes, offset: int, size: int, label: str) -> bytes:
    require(0 <= offset <= len(data) and 0 <= size <= len(data) - offset, f"{label}: out of bounds")
    return data[offset:offset + size]


def unpack(fmt: str, data: bytes, offset: int, label: str):
    checked_slice(data, offset, struct.calcsize(fmt), label)
    return struct.unpack_from(fmt, data, offset)


def cstring(data: bytes, offset: int, label: str) -> str:
    require(0 <= offset < len(data), f"{label}: invalid string offset")
    end = data.find(b"\0", offset)
    require(end >= 0, f"{label}: unterminated string")
    return data[offset:end].decode("utf-8", errors="strict")


def parse_elf(data: bytes) -> dict:
    header = unpack("<16sHHIQQQIHHHHHH", data, 0, "ELF header")
    ident, elf_type, machine, version, _, phoff, shoff, _, ehsize, phentsize, phnum, shentsize, shnum, shstrndx = header
    require(ident[:7] == b"\x7fELF\x02\x01\x01", "expected little-endian ELF64 version 1")
    require(elf_type == 3 and machine == 183 and version == 1, "expected AArch64 shared ELF")
    require(ehsize == 64 and shentsize == 64 and shnum > 0, "unsupported ELF section headers")
    require(phentsize == 56 and phnum > 0, "unsupported ELF program headers")
    require(shstrndx < shnum, "invalid ELF section-name table")
    checked_slice(data, shoff, shnum * shentsize, "ELF section table")
    checked_slice(data, phoff, phnum * phentsize, "ELF program table")
    sections = []
    for i in range(shnum):
        fields = unpack("<IIQQQQIIQQ", data, shoff + i * shentsize, "ELF section")
        name, kind, flags, address, offset, size, link, info, align, entsize = fields
        if kind != 8:
            checked_slice(data, offset, size, "ELF section payload")
        sections.append(dict(name_offset=name, type=kind, flags=flags, address=address, offset=offset, size=size, link=link, info=info, alignment=align, entry_size=entsize))
    strings = sections[shstrndx]
    names = checked_slice(data, strings["offset"], strings["size"], "ELF section names")
    for section in sections:
        section["name"] = cstring(names, section["name_offset"], "ELF section name")
    segments = []
    for i in range(phnum):
        kind, flags, offset, address, _, filesz, memsz, align = unpack("<IIQQQQQQ", data, phoff + i * phentsize, "ELF program header")
        checked_slice(data, offset, filesz, "ELF segment")
        segments.append(dict(type=kind, flags=flags, offset=offset, address=address, file_size=filesz, memory_size=memsz, alignment=align))
    return {"sections": sections, "segments": segments}


def virtual_to_file(elf: dict, address: int, size: int = 1) -> int:
    matches = [s["offset"] + address - s["address"] for s in elf["segments"] if s["type"] == 1 and s["address"] <= address and address + size <= s["address"] + s["file_size"]]
    require(len(matches) == 1, f"ELF address {address:#x} has no unique file-backed LOAD mapping")
    return matches[0]


def inspect_native_identity(data: bytes, expected_package: str) -> dict:
    elf = parse_elf(data)
    symbols = set()
    for section in elf["sections"]:
        if section["type"] not in (2, 11):
            continue
        require(section["entry_size"] == 24 and section["size"] % 24 == 0, "invalid ELF symbol table")
        require(section["link"] < len(elf["sections"]), "invalid ELF symbol string-table link")
        strings = elf["sections"][section["link"]]
        table = checked_slice(data, strings["offset"], strings["size"], "ELF symbol strings")
        for offset in range(section["offset"], section["offset"] + section["size"], 24):
            name, _, _, index, address, size = unpack("<IBBHQQ", data, offset, "ELF symbol")
            if cstring(table, name, "ELF symbol name") == "application_config":
                require(index != 0, "application_config is undefined")
                symbols.add((address, size))
    require(symbols == {(APPLICATION_CONFIG_ADDRESS, APPLICATION_CONFIG_SIZE)}, "application_config symbol does not match pinned ELF")
    field_address = APPLICATION_CONFIG_ADDRESS + APPLICATION_CONFIG_PACKAGE_FIELD_OFFSET
    virtual_to_file(elf, field_address, 8)
    relocations = []
    for section in elf["sections"]:
        if section["type"] != 4:
            continue
        require(section["entry_size"] == 24 and section["size"] % 24 == 0, "invalid ELF RELA section")
        for offset in range(section["offset"], section["offset"] + section["size"], 24):
            address, info, addend = unpack("<QQq", data, offset, "ELF RELA")
            if address == field_address:
                relocations.append((section["name"], offset, info & 0xFFFFFFFF, info >> 32, addend))
    require(len(relocations) == 1, "application_config package field needs exactly one RELA relocation")
    section_name, relocation_offset, kind, symbol_index, addend = relocations[0]
    require(kind == 1027 and symbol_index == 0, "package field is not AArch64 R_RELATIVE with symbol zero")
    require(addend == NATIVE_STRING_OFFSET, "package-field relocation addend differs from pinned ELF")
    package_bytes = expected_package.encode("ascii") + b"\0"
    require(len(package_bytes) == 19, "native package identity must occupy 18 bytes followed by NUL")
    string_offset = virtual_to_file(elf, addend, len(package_bytes))
    require(string_offset == NATIVE_STRING_OFFSET, "native package file offset differs from pinned ELF")
    require(checked_slice(data, string_offset, 19, "native package") == package_bytes, "native package string differs from expected identity")
    require(data.count(package_bytes) == 1, "native package string is not unique")
    return {"sha256": sha256(data), "package": expected_package, "application_config_address": hex(APPLICATION_CONFIG_ADDRESS), "application_config_size": APPLICATION_CONFIG_SIZE, "field_offset_in_application_config": hex(APPLICATION_CONFIG_PACKAGE_FIELD_OFFSET), "field_address": hex(field_address), "relocation_section": section_name, "relocation_file_offset": hex(relocation_offset), "relocation_type": "R_AARCH64_RELATIVE", "relocation_type_number": kind, "relocation_symbol_index": symbol_index, "relocation_addend": hex(addend), "string_file_offset": hex(string_offset), "string_field_size": 18, "nul_terminated_storage_size": 19}


def patch_native_identity(data: bytes) -> tuple[bytes, dict]:
    """Return the sole permitted native patch, after pinned hash and ELF checks."""
    require(sha256(data) == SOURCE_NATIVE_SHA256, "native source SHA256 is not the pinned Cinderbox v0.8.1 image")
    before = inspect_native_identity(data, SOURCE_PACKAGE)
    offset = int(before["string_file_offset"], 16)
    replacement = TARGET_PACKAGE.encode("ascii")
    patched = data[:offset] + replacement + data[offset + 18:]
    after = inspect_native_identity(patched, TARGET_PACKAGE)
    changed = [i for i, (old, new) in enumerate(zip(data, patched)) if old != new]
    require(len(patched) == len(data) and changed == list(range(offset + 4, offset + 8)), "native patch exceeded exact game-to-sync byte replacement")
    return patched, {"source": before, "target": after, "allowed_span": {"offset": offset, "size": 18}, "changed_byte_offsets": changed, "changed_byte_count": len(changed)}


def lz4_block(data: bytes, expected_size: int) -> bytes:
    require(0 < expected_size <= 128 * 1024 * 1024, "invalid XALZ decompressed size")
    output = bytearray()
    cursor = 0

    def length(initial: int) -> int:
        nonlocal cursor
        value = initial
        if initial == 15:
            while True:
                require(cursor < len(data), "truncated LZ4 extended length")
                extra = data[cursor]
                cursor += 1
                value += extra
                require(value <= expected_size, "LZ4 length exceeds declared output size")
                if extra != 255:
                    break
        return value

    while cursor < len(data):
        token = data[cursor]
        cursor += 1
        literal_size = length(token >> 4)
        require(len(output) + literal_size <= expected_size, "LZ4 literals exceed declared output size")
        output.extend(checked_slice(data, cursor, literal_size, "LZ4 literals"))
        cursor += literal_size
        if cursor == len(data):
            break
        distance = unpack("<H", data, cursor, "LZ4 match offset")[0]
        cursor += 2
        require(0 < distance <= len(output), "invalid LZ4 match offset")
        match_size = length(token & 15) + 4
        require(len(output) + match_size <= expected_size, "LZ4 match exceeds declared output size")
        pattern = bytes(output[-distance:])
        output.extend((pattern * ((match_size + distance - 1) // distance))[:match_size])
    require(len(output) == expected_size, "LZ4 output size differs from XALZ header")
    return bytes(output)


def managed_store_hashes(image: bytes) -> dict:
    elf = parse_elf(image)
    payloads = [s for s in elf["sections"] if s["name"] == "payload" and s["type"] == 1]
    require(len(payloads) == 1, "assembly-store ELF needs exactly one payload section")
    base = payloads[0]["offset"]
    payload_end = base + payloads[0]["size"]
    require(base == 16384 and image[base:base + 4] == b"XABA", "assembly store payload has unexpected XABA header")
    version, count, index_count, index_size = unpack("<4I", image, base + 4, "assembly-store header")
    require((version, count, index_count, index_size) == (STORE_VERSION, STORE_ENTRY_COUNT, 514, 6682), "assembly-store header differs from pinned 257-entry format")
    descriptors = base + 20 + index_size
    checked_slice(image, base + 20, index_size + count * 28, "assembly-store index and descriptors")
    cursor = descriptors + count * 28
    names = []
    for _ in range(count):
        size = unpack("<I", image, cursor, "assembly-store name length")[0]
        cursor += 4
        require(0 < size <= 4096, "invalid assembly name length")
        name = checked_slice(image, cursor, size, "assembly-store name").decode("utf-8", errors="strict")
        require("\0" not in name, "assembly name contains NUL")
        names.append(name)
        cursor += size
    require(len(set(names)) == count, "duplicate assembly-store names")
    entries = []
    ranges = []
    for ordinal, name in enumerate(names):
        mapping, offset, size, debug_offset, debug_size, config_offset, config_size = unpack("<7I", image, descriptors + ordinal * 28, "assembly-store descriptor")
        require(mapping == ordinal, "assembly-store mapping differs from pinned ordinal order")
        require(cursor <= base + offset < base + offset + size <= payload_end, "assembly payload overlaps store metadata, is empty, or exceeds payload section")
        packed = checked_slice(image, base + offset, size, "assembly-store payload")
        ranges.append((base + offset, base + offset + size))
        for auxiliary_offset, auxiliary_size in ((debug_offset, debug_size), (config_offset, config_size)):
            require((auxiliary_offset == 0) == (auxiliary_size == 0), "incomplete auxiliary assembly-store descriptor")
            if auxiliary_size:
                require(cursor <= base + auxiliary_offset < base + auxiliary_offset + auxiliary_size <= payload_end, "auxiliary assembly payload exceeds store section")
                checked_slice(image, base + auxiliary_offset, auxiliary_size, "assembly auxiliary payload")
        compressed_index = None
        if packed[:4] == b"XALZ":
            compressed_index, expected_size = unpack("<2I", packed, 4, "XALZ header")
            assembly = lz4_block(packed[12:], expected_size)
            encoding = "XALZ/raw-LZ4"
        else:
            assembly = packed
            encoding = "uncompressed"
        require(assembly[:2] == b"MZ", f"{name}: decoded entry is not a PE image")
        entries.append({"ordinal": ordinal, "name": name, "mapping_index": mapping, "data_offset": offset, "packed_size": size, "encoding": encoding, "compressed_index": compressed_index, "uncompressed_size": len(assembly), "packed_sha256": sha256(packed), "sha256": sha256(assembly)})
    ordered = sorted(ranges)
    require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])), "overlapping assembly payloads")
    return {"member": STORE_MEMBER, "sha256": sha256(image), "store_offset": base, "version": hex(version), "entry_count": count, "index_count": index_count, "compressed_entries": sum(e["compressed_index"] is not None for e in entries), "entries": entries}


def manifest_package(data: bytes) -> str:
    kind, header_size, total = unpack("<HHI", data, 0, "AXML header")
    require(kind == 3 and header_size == 8 and total == len(data), "expected complete Android binary XML document")
    strings = None
    cursor = header_size
    while cursor < total:
        kind, chunk_header, chunk_size = unpack("<HHI", data, cursor, "AXML chunk")
        require(chunk_size >= chunk_header >= 8, "invalid AXML chunk sizes")
        checked_slice(data, cursor, chunk_size, "AXML chunk")
        if kind == 1:
            require(strings is None and chunk_header >= 28, "duplicate or invalid AXML string pool")
            count, _, flags, start, _ = unpack("<5I", data, cursor + 8, "AXML string-pool header")
            require(count <= chunk_size // 4, "invalid AXML string count")
            checked_slice(data, cursor + chunk_header, count * 4, "AXML string offsets")
            pool = checked_slice(data, cursor, chunk_size, "AXML string pool")
            strings = []
            for i in range(count):
                offset = start + unpack("<I", pool, chunk_header + i * 4, "AXML string offset")[0]
                if flags & 0x100:
                    for _ in range(2):
                        first = checked_slice(pool, offset, 1, "AXML UTF8 length")[0]
                        offset += 1
                        size = first
                        if first & 0x80:
                            size = ((first & 0x7F) << 8) | checked_slice(pool, offset, 1, "AXML UTF8 length")[0]
                            offset += 1
                    value = checked_slice(pool, offset, size, "AXML UTF8 value").decode("utf-8", errors="strict")
                    require(checked_slice(pool, offset + size, 1, "AXML UTF8 terminator") == b"\0", "unterminated AXML UTF8 string")
                else:
                    size = unpack("<H", pool, offset, "AXML UTF16 length")[0]
                    offset += 2
                    if size & 0x8000:
                        size = ((size & 0x7FFF) << 16) | unpack("<H", pool, offset, "AXML UTF16 length")[0]
                        offset += 2
                    value = checked_slice(pool, offset, size * 2, "AXML UTF16 value").decode("utf-16-le", errors="strict")
                    require(checked_slice(pool, offset + size * 2, 2, "AXML UTF16 terminator") == b"\0\0", "unterminated AXML UTF16 string")
                strings.append(value)
        elif kind == 0x102:
            require(strings is not None and chunk_header == 16, "AXML element precedes string pool or has unexpected header")
            _, name, attribute_start, attribute_size, attribute_count, _, _, _ = unpack("<II6H", data, cursor + 16, "AXML element")
            require(name < len(strings), "invalid AXML element name")
            if strings[name] == "manifest":
                require(attribute_size == 20, "unexpected manifest attribute size")
                packages = []
                for i in range(attribute_count):
                    position = cursor + 16 + attribute_start + i * attribute_size
                    require(position + 20 <= cursor + chunk_size, "manifest attribute exceeds element chunk")
                    namespace, name, raw, value_size, _, value_type, value = unpack("<IIIHBBI", data, position, "manifest attribute")
                    require(name < len(strings), "invalid manifest attribute name")
                    if strings[name] == "package" and namespace == 0xFFFFFFFF:
                        require(value_size == 8 and value_type == 3 and value < len(strings), "manifest package is not a string attribute")
                        package = strings[value]
                        if raw != 0xFFFFFFFF:
                            require(raw < len(strings) and strings[raw] == package, "manifest package raw and typed values differ")
                        packages.append(package)
                require(len(packages) == 1, "manifest needs one unnamespaced package attribute")
                return packages[0]
        cursor += chunk_size
    raise VerificationError("AXML manifest element not found")


def signature_member(name: str) -> bool:
    return SIGNATURE_NAME.fullmatch(name) is not None


def member_category(name: str) -> str:
    if name == "resources.arsc":
        return "resources_arsc"
    if name.startswith("res/"):
        return "res"
    if name.startswith("assets/"):
        return "assets"
    if name.lower().endswith(".dex"):
        return "dex"
    if name == STORE_MEMBER:
        return "managed_store"
    return "other"


def compare_zip_payloads(source: zipfile.ZipFile, target: zipfile.ZipFile, baseline: bool) -> dict:
    source_names, target_names = source.namelist(), target.namelist()
    require(len(source_names) == len(set(source_names)), "source APK contains duplicate ZIP names")
    require(len(target_names) == len(set(target_names)), "target APK contains duplicate ZIP names")
    source_signatures = {n for n in source_names if signature_member(n)}
    target_signatures = {n for n in target_names if signature_member(n)}
    source_payloads, target_payloads = set(source_names) - source_signatures, set(target_names) - target_signatures
    missing, added = sorted(source_payloads - target_payloads), sorted(target_payloads - source_payloads)
    changed, violations = [], []
    counts = Counter()
    for name in sorted(source_payloads & target_payloads):
        before, after = source.read(name), target.read(name)
        category = member_category(name)
        counts[category] += 1
        if before != after:
            changed.append({"name": name, "source_sha256": sha256(before), "target_sha256": sha256(after), "source_size": len(before), "target_size": len(after)})
            resource_branding = False
            if not baseline and name == "resources.arsc":
                from patch_resources import verify_resources
                try:
                    verify_resources(before, after)
                    resource_branding = True
                except ValueError:
                    # Unsupported tables remain ordinary protected-member violations.
                    resource_branding = False
            if baseline or (name not in ("AndroidManifest.xml", NATIVE_MEMBER) and not resource_branding):
                violations.append(name)
    return {"ok": not (missing or added or violations), "comparison": "uncompressed ZIP entry bytes; ZIP compression, alignment and APK signing block may differ", "source_entry_count": len(source_names), "target_entry_count": len(target_names), "compared_non_signature_members": sum(counts.values()), "category_counts": dict(counts), "changed_members": changed, "unexpected_changed_members": violations, "missing_members": missing, "added_members": added, "source_signature_members": sorted(source_signatures), "target_signature_members": sorted(target_signatures)}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_apks(source_path: str | Path, target_path: str | Path, baseline: bool = False) -> dict:
    source_path, target_path = Path(source_path).resolve(), Path(target_path).resolve()
    report = {"schema_version": 1, "ok": False, "mode": "baseline" if baseline else "renamed-host", "source": {"path": str(source_path)}, "target": {"path": str(target_path)}, "checks": [], "errors": []}

    def run_check(name, action):
        try:
            result = action()
            report[name] = result
            if isinstance(result, dict) and result.get("ok") is False:
                raise VerificationError("non-signature ZIP member sets or payload bytes differ; see zip_payloads details")
            report["checks"].append({"name": name, "ok": True})
            return result
        except (VerificationError, OSError, ValueError, struct.error, zipfile.BadZipFile, KeyError, RuntimeError) as error:
            report["checks"].append({"name": name, "ok": False})
            report["errors"].append({"check": name, "message": str(error)})
            return None

    try:
        for key, path in (("source", source_path), ("target", target_path)):
            report[key].update(size=path.stat().st_size, sha256=file_sha256(path))
        require(report["source"]["sha256"] == SOURCE_APK_SHA256, "source APK SHA256 differs from pinned Cinderbox v0.8.1")
        report["checks"].append({"name": "pinned_source_apk", "ok": True})
        with zipfile.ZipFile(source_path) as source, zipfile.ZipFile(target_path) as target:
            run_check("zip_payloads", lambda: compare_zip_payloads(source, target, baseline))

            def manifests():
                before = manifest_package(source.read("AndroidManifest.xml"))
                after = manifest_package(target.read("AndroidManifest.xml"))
                require(before == SOURCE_PACKAGE, "source manifest package differs from pinned identity")
                expected = SOURCE_PACKAGE if baseline else TARGET_PACKAGE
                require(after == expected, f"target manifest package is not {expected}")
                return {"source_package": before, "target_package": after}

            run_check("manifest_identity", manifests)

            def native():
                before, after = source.read(NATIVE_MEMBER), target.read(NATIVE_MEMBER)
                patched, details = patch_native_identity(before)
                expected = before if baseline else patched
                require(after == expected, "target native bytes differ from the sole permitted identity patch")
                actual = inspect_native_identity(after, SOURCE_PACKAGE if baseline else TARGET_PACKAGE)
                return {"source": details["source"], "target": actual, "allowed_span": details["allowed_span"], "changed_byte_offsets": [] if baseline else details["changed_byte_offsets"], "changed_byte_count": 0 if baseline else details["changed_byte_count"]}

            run_check("native_identity", native)

            def stores():
                before, after = source.read(STORE_MEMBER), target.read(STORE_MEMBER)
                original, candidate = managed_store_hashes(before), managed_store_hashes(after)
                require(before == after, "assembly-store ELF bytes changed")
                require(original["entries"] == candidate["entries"], "decoded assembly hashes or descriptors changed")
                entries = [{**entry, "source_sha256": entry["sha256"], "target_sha256": other["sha256"], "match": entry == other} for entry, other in zip(original["entries"], candidate["entries"])]
                return {"source": {k: v for k, v in original.items() if k != "entries"}, "target": {k: v for k, v in candidate.items() if k != "entries"}, "all_entries_match": True, "entries": entries}

            run_check("managed_store", stores)
    except (VerificationError, OSError, ValueError, struct.error, zipfile.BadZipFile, KeyError, RuntimeError) as error:
        report["errors"].append({"check": "input", "message": str(error)})
    report["ok"] = not report["errors"] and len(report["checks"]) == 5 and all(c["ok"] for c in report["checks"])
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="pinned original Cinderbox v0.8.1 APK")
    parser.add_argument("target", help="candidate renamed APK (or original in baseline mode)")
    parser.add_argument("--baseline", action="store_true", help="require original identity and identical non-signature payloads")
    arguments = parser.parse_args(argv)
    result = verify_apks(arguments.source, arguments.target, arguments.baseline)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
