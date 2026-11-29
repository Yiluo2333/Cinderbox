"""Append-only branding patch for the pinned Cinderbox 0.8.1 resource table.

Preserve resource IDs, configurations, old string bytes, and upstream references.
Redirect only approved Res_value.data words to newly appended global strings.
The five self-reference resources extend the first three targets after explicit
approval; their translations/placeholders change only at the Cinderbox literal.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import re
import struct

from axml import BinaryXmlError, Chunk, StringPool


SOURCE_SHA256 = 'f7b6e90e4d59a05a6e9b5556acde2338028b39a9084f12cef1c5aab1a8c951bf'
SOURCE_SIZE = 1304376
PATCHED_SHA256 = '060651df3fffcbd290b8a24d77a4c2b405f37936090c3e75cd66765b1b50b436'
BRAND = '星露云盒'
TABLE, POOL, PACKAGE, TYPE = 0x0002, 0x0001, 0x0200, 0x0201
NO_ENTRY = 0xFFFFFFFF


class ResourcePatchError(ValueError):
    """An unsupported/noncanonical resource table must not be published."""


@dataclass(frozen=True)
class Target:
    name: str
    configurations: int
    replacement: str | None = None


TARGETS = {
    0x7F0F0021: Target('app_name', 1, BRAND),
    0x7F0F004A: Target('home_credits_description', 13, BRAND + '的维护者、原作者与贡献者'),
    0x7F0F006D: Target('home_version', 13, BRAND + ' v{0} | SMAPI {1}'),
    0x7F0F0124: Target('permission_denied_message', 13),
    0x7F0F0125: Target('permission_description', 13),
    0x7F0F012B: Target('permission_reinstall_message', 1),
    0x7F0F0164: Target('setup_choice_description', 13),
    0x7F0F01A2: Target('updates_cinderbox_available', 13),
}
PRESERVED_BRAND_RESOURCES = {
    0x7F0F004F: 'home_discord_description',
    0x7F0F0058: 'home_pack_label',
    0x7F0F0101: 'pack_description',
    0x7F0F0119: 'pack_title',
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ResourcePatchError(message)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _chunks(data: bytes, start: int, end: int) -> list[Chunk]:
    _require(0 <= start <= end <= len(data), 'Chunk range is out of bounds')
    result = []
    while start < end:
        _require(start % 4 == 0 and end - start >= 8, 'Unaligned/truncated chunk header')
        kind, header, size = struct.unpack_from('<HHI', data, start)
        _require(header >= 8 and header % 4 == 0 and size >= header and size % 4 == 0,
                 'Invalid chunk header/size/alignment')
        _require(size <= end - start, 'Chunk exceeds its enclosing range')
        result.append(Chunk(kind, header, start, data[start:start + size]))
        start += size
    _require(start == end, 'Trailing bytes outside chunk structure')
    return result


def _pool(chunk: Chunk) -> StringPool:
    _require(chunk.type == POOL, 'Expected string-pool chunk')
    try:
        return StringPool(chunk)
    except (BinaryXmlError, struct.error, UnicodeError) as error:
        raise ResourcePatchError('Invalid resource string pool: ' + str(error)) from error


def _locale(config: bytes) -> str:
    # Only a label: reports also retain each complete configuration byte string.
    if not any(config[8:12]):
        return 'default'
    def unpack(raw: bytes, base: str) -> str:
        if raw[0] & 0x80:
            return ''.join(chr(ord(base) + x) for x in (
                raw[1] & 0x1F, ((raw[1] & 0xE0) >> 5) | ((raw[0] & 3) << 3),
                (raw[0] & 0x7C) >> 2))
        return raw.rstrip(b'\0').decode('ascii', errors='backslashreplace')
    language, country = unpack(config[8:10], 'a'), unpack(config[10:12], '0')
    return language + ('-r' + country if country else '')


@dataclass(frozen=True)
class Entry:
    resource_id: int
    name: str
    config: bytes
    data_offset: int
    string_index: int
    text: str


@dataclass
class Table:
    pool_chunk: Chunk
    pool: StringPool
    entries: list[Entry]


def _parse(data: bytes) -> Table:
    _require(isinstance(data, bytes) and len(data) >= 12, 'Expected complete resources.arsc bytes')
    kind, header, size, package_count = struct.unpack_from('<HHII', data)
    _require(kind == TABLE and 12 <= header <= len(data) and header % 4 == 0,
             'Invalid resource-table header')
    _require(size == len(data), 'Resource-table size mismatch or trailing bytes')
    children = _chunks(data, header, len(data))
    pools = [c for c in children if c.type == POOL]
    packages = [c for c in children if c.type == PACKAGE]
    _require(len(pools) == 1 and package_count == len(packages) and package_count > 0,
             'Expected one global pool and the declared package count')
    global_pool, entries, identities = _pool(pools[0]), [], set()
    for package in packages:
        _require(package.header_size >= 284, 'Truncated resource-package header')
        package_id = struct.unpack_from('<I', data, package.offset + 8)[0]
        _require(1 <= package_id <= 255, 'Invalid resource-package ID')
        type_offset, key_offset = (struct.unpack_from('<I', data, package.offset + n)[0]
                                   for n in (268, 276))
        type_id_offset = (struct.unpack_from('<I', data, package.offset + 284)[0]
                          if package.header_size >= 288 else 0)
        children = _chunks(data, package.offset + package.header_size,
                           package.offset + len(package.original))
        by_offset = {c.offset - package.offset: c for c in children}
        _require(type_offset in by_offset and key_offset in by_offset, 'Missing package name pools')
        types, keys = _pool(by_offset[type_offset]), _pool(by_offset[key_offset])
        for chunk in children:
            if chunk.type != TYPE:
                continue
            _require(chunk.header_size >= 24, 'Truncated resource-type header')
            type_id, flags, reserved, count, start = struct.unpack_from('<BBHII', data, chunk.offset + 8)
            _require(type_id > 0 and type_id - 1 < len(types.strings), 'Invalid resource-type ID')
            actual_type = type_id + type_id_offset
            if package_id != 0x7F or actual_type != 0x0F:
                continue
            _require(types.get(type_id - 1) == 'string', 'Target resource type is not string')
            # Never guess at sparse/offset16/compact layouts from a different host.
            _require(flags == 0 and reserved == 0, 'Unsupported target-type offset layout')
            config = data[chunk.offset + 20:chunk.offset + chunk.header_size]
            _require(len(config) >= 12 and struct.unpack_from('<I', config)[0] == len(config),
                     'Resource configuration size mismatch')
            _require(chunk.header_size + count * 4 <= start <= len(chunk.original) and start % 4 == 0,
                     'Invalid target entry-offset array or entry-data start')
            for index in range(count):
                relative = struct.unpack_from('<I', data, chunk.offset + chunk.header_size + index * 4)[0]
                if relative == NO_ENTRY:
                    continue
                _require(relative % 4 == 0 and start + relative + 8 <= len(chunk.original),
                         'Resource entry offset is outside type chunk')
                position = chunk.offset + start + relative
                entry_size, entry_flags, key = struct.unpack_from('<HHI', data, position)
                _require(entry_size >= 8 and position + entry_size <= chunk.offset + len(chunk.original),
                         'Invalid resource-entry header size')
                resource_id = (package_id << 24) | (actual_type << 16) | index
                if resource_id not in TARGETS and resource_id not in PRESERVED_BRAND_RESOURCES:
                    continue
                _require(entry_flags == 0 and entry_size == 8, 'Target string entry must be simple/noncompact')
                value_offset = position + entry_size
                _require(value_offset + 8 <= chunk.offset + len(chunk.original), 'Truncated resource value')
                value_size, zero, value_type, value = struct.unpack_from('<HBBI', data, value_offset)
                _require(value_size == 8 and zero == 0 and value_type == 3,
                         'Target value is not a standard string Res_value')
                name = keys.get(key)
                expected = TARGETS[resource_id].name if resource_id in TARGETS else PRESERVED_BRAND_RESOURCES[resource_id]
                _require(name == expected, 'Resource ID/key name disagreement: ' + hex(resource_id))
                identity = resource_id, config
                _require(identity not in identities, 'Duplicate resource/configuration identity')
                identities.add(identity)
                entries.append(Entry(resource_id, name, config, value_offset + 4, value, global_pool.get(value)))
    counts = Counter(e.resource_id for e in entries if e.resource_id in TARGETS)
    _require(counts == Counter({rid: spec.configurations for rid, spec in TARGETS.items()}),
             'Approved resource/configuration coverage differs from pinned source')
    _require(all(any(e.resource_id == rid and _locale(e.config) == 'default' for e in entries)
                 for rid in TARGETS), 'A target default configuration is missing')
    return Table(pools[0], global_pool, entries)


def _replacement(entry: Entry) -> str:
    spec = TARGETS[entry.resource_id]
    if spec.replacement is None and 'Cinderbox' not in entry.text:
        return entry.text
    _require('Cinderbox' in entry.text, 'Original target does not contain its expected brand')
    if entry.resource_id == 0x7F0F0021:
        _require(entry.text == 'Cinderbox', 'Unexpected app_name template')
    if entry.resource_id == 0x7F0F006D:
        _require(entry.text == 'Cinderbox v{0} | SMAPI {1}', 'Unexpected home_version template')
    value = spec.replacement if spec.replacement is not None else entry.text.replace('Cinderbox', BRAND)
    _require(re.findall(r'\{[^{}]*\}', value) == re.findall(r'\{[^{}]*\}', entry.text),
             'Formatting placeholders changed')
    return value


def _canonical_patch(data: bytes) -> tuple[bytes, dict]:
    table = _parse(data)
    count, changed, edits = len(table.pool.strings), bytearray(data), []
    for entry in table.entries:
        if entry.resource_id not in TARGETS:
            continue
        text = _replacement(entry)
        if text == entry.text:
            continue
        index = table.pool.intern(text)
        _require(index >= count, 'New branding unexpectedly aliases an original global string')
        struct.pack_into('<I', changed, entry.data_offset, index)
        edits.append({'resource_id': f'0x{entry.resource_id:08x}', 'name': entry.name,
                      'locale': _locale(entry.config), 'configuration_hex': entry.config.hex(),
                      'before': entry.text, 'after': text, 'old_string_index': entry.string_index,
                      'new_string_index': index, 'data_offset_before': entry.data_offset,
                      'rule': 'fixed_brand_template' if TARGETS[entry.resource_id].replacement is not None
                              else 'brand_only_in_approved_application_self_reference'})
    pool_bytes, offset = table.pool.to_bytes(), table.pool_chunk.offset
    old_size = len(table.pool_chunk.original)
    output = bytearray(changed[:offset] + pool_bytes + changed[offset + old_size:])
    struct.pack_into('<I', output, 4, len(output))
    growth = len(pool_bytes) - old_size
    for edit in edits:
        edit['data_offset_after'] = edit['data_offset_before'] + (growth if edit['data_offset_before'] >= offset + old_size else 0)
    result, parsed = bytes(output), _parse(bytes(output))
    _require([(e.resource_id, e.name, e.config) for e in parsed.entries] ==
             [(e.resource_id, e.name, e.config) for e in table.entries], 'Resource IDs/names/configurations changed')
    _require(parsed.pool.strings[:count] == table.pool.strings[:count] and
             parsed.pool.string_data.startswith(table.pool.string_data), 'Original global strings/bytes changed')
    _require(parsed.pool.style_data == table.pool.style_data and parsed.pool.style_offsets == table.pool.style_offsets,
             'Original string styles changed')
    return result, {
        'source_sha256': _sha(data), 'output_sha256': _sha(result), 'source_bytes': len(data),
        'output_bytes': len(result), 'appended_bytes': growth, 'global_pool_offset': offset,
        'global_pool_old_bytes': old_size, 'global_pool_new_bytes': len(pool_bytes),
        'original_global_string_count': count, 'new_global_string_count': len(parsed.pool.strings),
        'appended_strings': [{'index': i, 'value': value} for i, value in
                             enumerate(parsed.pool.strings[count:], count)],
        'modified_value_count': len(edits), 'modified_resource_count': len(TARGETS), 'modified_values': edits,
        'target_configuration_count': sum(t.configurations for t in TARGETS.values()),
        'unchanged_target_configurations': [
            {'resource_id': f'0x{e.resource_id:08x}', 'name': e.name, 'locale': _locale(e.config),
             'configuration_hex': e.config.hex(), 'reason': 'translation_has_no_old_brand'}
            for e in table.entries if e.resource_id in TARGETS and 'Cinderbox' not in e.text],
        'resource_ids_preserved': True, 'configurations_preserved': True,
        'original_global_strings_preserved': True, 'original_string_styles_preserved': True,
        'scope': 'Append global strings; redirect only approved Res_value.data words; update table size.',
        'expanded_scope_reason': 'Five inspected permission/setup/update resources name the current app; explicitly approved brand-only replacement preserves their translations and placeholders.',
        'preserved_upstream_brand_resources': [{'resource_id': f'0x{rid:08x}', 'name': name}
                                             for rid, name in PRESERVED_BRAND_RESOURCES.items()],
    }


def patch_resources(data: bytes) -> tuple[bytes, dict]:
    """Accept the pinned original, or return its exact canonical patch unchanged."""
    _require(isinstance(data, bytes), 'resources.arsc must be bytes')
    digest = _sha(data)
    if digest == PATCHED_SHA256:
        table = _parse(data)
        return data, {'source_sha256': SOURCE_SHA256, 'input_sha256': digest, 'output_sha256': digest,
                      'input_bytes': len(data), 'output_bytes': len(data), 'changed': False,
                      'idempotent': True, 'source_gate': 'exact_canonical_patched_sha256',
                      'modified_resource_count': len(TARGETS),
                      'target_configuration_count': sum(t.configurations for t in TARGETS.values()),
                      'global_string_count': len(table.pool.strings)}
    _require(len(data) == SOURCE_SIZE and digest == SOURCE_SHA256,
             'Unsupported resources.arsc; require pinned original Cinderbox 0.8.1 or exact canonical patch')
    output, report = _canonical_patch(data)
    _require(_sha(output) == PATCHED_SHA256, 'Canonical output differs from pinned digest')
    report.update({'changed': True, 'idempotent': False, 'source_gate': 'exact_original_sha256'})
    return output, report


def verify_resources(before: bytes, after: bytes) -> dict:
    """Recompute expected bytes from source; reject every non-whitelisted edit.

    An exact canonical input may only remain identical (idempotence). Never trust
    a caller-supplied report, claimed edit offsets, or after-image string values.
    """
    _require(isinstance(before, bytes) and isinstance(after, bytes), 'Verification inputs must be bytes')
    expected, report = patch_resources(before)
    _require(after == expected, 'Resource verification rejected non-whitelisted/noncanonical byte changes')
    result = dict(report)
    result.update({'verified': True, 'expected_bytes_recomputed': _sha(before) == SOURCE_SHA256,
                   'canonical_expected_bytes_match': True, 'non_whitelisted_changes': False,
                   'after_sha256': _sha(after)})
    return result
