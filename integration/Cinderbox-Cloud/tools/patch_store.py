"""Append selected raw PE entries to the pinned .NET Android assembly store.

The XABA index, entry ordinals and mapping indices stay intact. The payload
remains ELF section 10 at file offset 0x4000. Only replacement descriptors,
payload sh_size and the relocated section-header-table pointer change.
"""
from __future__ import annotations
import hashlib
import struct

from verify_host import lz4_block, managed_store_hashes, parse_elf

SOURCE_SHA256 = 'f60024e73f8ccb6db5237eb9d06698c8516a5388646037ec05b180d82686e514'


def require(value, message):
    if not value:
        raise ValueError(message)


def _layout(image: bytes) -> dict:
    elf = parse_elf(image)
    sections = elf['sections']
    require(len(sections) == 11 and sections[10]['name'] == 'payload', 'Pinned payload section must be section 10')
    payload = sections[10]
    base = payload['offset']
    require(base == 0x4000 and image[base:base + 4] == b'XABA', 'Payload must begin at 0x4000 with XABA')
    version, count, index_count, index_size = struct.unpack_from('<4I', image, base + 4)
    require((version, count, index_count, index_size) == (0x80010003, 257, 514, 6682), 'Unsupported assembly-store layout')
    descriptors = base + 20 + index_size
    cursor = descriptors + count * 28
    names = []
    for _ in range(count):
        require(cursor + 4 <= len(image), 'Truncated assembly name length')
        size = struct.unpack_from('<I', image, cursor)[0]
        cursor += 4
        require(0 < size <= 4096 and cursor + size <= len(image), 'Invalid assembly name bounds')
        names.append(image[cursor:cursor + size].decode('utf-8'))
        cursor += size
    require(len(set(names)) == count, 'Duplicate assembly names')
    entries = {}
    for ordinal, name in enumerate(names):
        mapping, offset, size, *_ = struct.unpack_from('<7I', image, descriptors + ordinal * 28)
        require(mapping == ordinal and cursor <= base + offset < base + offset + size <= base + payload['size'],
                'Invalid assembly descriptor')
        entries[name] = {'ordinal': ordinal, 'descriptor_offset': descriptors + ordinal * 28,
                         'data_offset': offset, 'size': size}
    shoff = struct.unpack_from('<Q', image, 40)[0]
    shentsize, shnum = struct.unpack_from('<HH', image, 58)
    require(shentsize == 64 and shnum == 11 and shoff + shentsize * shnum == len(image),
            'Pinned section-header table must be the final file structure')
    require(base + payload['size'] <= shoff, 'Section headers overlap payload')
    return {'elf': elf, 'base': base, 'payload': payload, 'payload_end': base + payload['size'],
            'entries': entries, 'shoff': shoff, 'shentsize': shentsize}


def extract_assemblies(image: bytes, names: list[str]) -> dict[str, bytes]:
    layout = _layout(image)
    result = {}
    for name in names:
        require(name in layout['entries'], f'Assembly is absent: {name}')
        entry = layout['entries'][name]
        start = layout['base'] + entry['data_offset']
        packed = image[start:start + entry['size']]
        if packed[:4] == b'XALZ':
            require(len(packed) >= 12, 'Truncated compressed assembly')
            _, expected = struct.unpack_from('<II', packed, 4)
            value = lz4_block(packed[12:], expected)
        else:
            value = packed
        require(value[:2] == b'MZ', 'Store entry is not a PE image')
        result[name] = value
    return result


def patch_store(image: bytes, replacements: dict[str, bytes]) -> tuple[bytes, dict]:
    require(hashlib.sha256(image).hexdigest() == SOURCE_SHA256, 'Require the pinned original assembly-store image')
    require(bool(replacements), 'At least one replacement is required')
    layout = _layout(image)
    require(set(replacements).issubset(layout['entries']), 'Unknown replacement assembly')
    end = layout['payload_end']
    require(all(section['size'] == 0 or section['name'] == 'payload' or
                section['offset'] + section['size'] <= end for section in layout['elf']['sections']),
            'Unexpected section data after payload')
    appended = bytearray()
    edits = []
    for name in sorted(replacements):
        value = replacements[name]
        require(isinstance(value, bytes) and value[:2] == b'MZ', 'Replacement must be raw PE bytes')
        padding = -(end + len(appended)) % 16
        appended.extend(b'\0' * padding)
        offset = end + len(appended) - layout['base']
        require(offset + len(value) < 0x100000000, 'Store uint32 bounds exceeded')
        appended.extend(value)
        entry = layout['entries'][name]
        edits.append({'name': name, 'ordinal': entry['ordinal'], 'mapping_index': entry['ordinal'],
                      'descriptor_offset': entry['descriptor_offset'],
                      'old_data_offset': entry['data_offset'], 'old_packed_size': entry['size'],
                      'new_data_offset': offset, 'new_size': len(value),
                      'encoding': 'uncompressed/raw-PE', 'sha256': hashlib.sha256(value).hexdigest()})
    delta = len(appended)
    output = bytearray(image[:end] + appended + image[end:])
    struct.pack_into('<Q', output, 40, layout['shoff'] + delta)
    payload_header = layout['shoff'] + delta + 10 * layout['shentsize']
    struct.pack_into('<Q', output, payload_header + 32, layout['payload']['size'] + delta)
    for edit in edits:
        struct.pack_into('<II', output, edit['descriptor_offset'] + 4, edit['new_data_offset'], edit['new_size'])
    result = bytes(output)
    verified = managed_store_hashes(result)
    require(verified['store_offset'] == 0x4000, 'Payload moved unexpectedly')
    extracted = extract_assemblies(result, list(replacements))
    require(extracted == replacements, 'Replacement read-back differs')
    return result, {'source_sha256': SOURCE_SHA256, 'output_sha256': hashlib.sha256(result).hexdigest(),
                    'source_bytes': len(image), 'output_bytes': len(result),
                    'payload_section_index': 10, 'payload_offset': 0x4000,
                    'original_entry_count': 257, 'index_and_mapping_unchanged': True,
                    'raw_pe_append': True, 'replacements': edits}
