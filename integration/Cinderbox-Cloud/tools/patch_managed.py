"""Pinpoint Cinderbox 0.8.1 save paths and cloud-edition update source.

Append a relocated copy of CLI metadata with appended #US literals. Preserve
all original metadata tables, token indices, GUID/MVID bytes and method RVAs.
Only proven ldstr operands are redirected; original #US entries remain intact.
The final PE section is extended because the original header has no free slot.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct

SOURCE_SHA256 = '9803e9dc6d67281e60ce892ea87ecb6aedabac02236d328edc4a1c1ea6798d48'
SOURCE_SIZE = 558080
SOURCE_MVID = '600dc7b2-a0d4-46cd-a6d7-d32913880925'
OLD_STRING_TOKEN = 0x700015A4
# File offset is the method header; IL offset is the ldstr opcode.
METHODS = (
    {'token': '0x060004d4', 'name': 'Cinderbox.Game.Paths.AppPathLayout.get_Saves',
     'file_offset': 89744, 'header_size': 1, 'il_offset': 6, 'il_size': 17,
     'il_sha256': 'f34b64e5fb4cb74deffe908e2cc0d86595a06ff25af5e962819e6530eb640066'},
    {'token': '0x060004d8', 'name': 'Cinderbox.Game.Paths.AppPathLayout..cctor',
     'file_offset': 89822, 'header_size': 1, 'il_offset': 24, 'il_size': 52,
     'il_sha256': '399d703ef807521349244062000a35d8d3bb2302405020ec22b0ab60320efe36'},
)
UPDATE_REPOSITORY = 'Yiluo2333/Cinderbox'
UPDATE_API = 'https://api.github.com/repos/' + UPDATE_REPOSITORY + '/releases/latest'
UPDATE_WEB = 'https://github.com/' + UPDATE_REPOSITORY + '/releases/latest'
UPDATE_TITLE = 'Cinderbox 云存档版'
UPDATE_METHODS = (
    {'token': '0x06000093', 'name': 'Cinderbox.Launcher.Updates.GitHubUpdateReleaseClient.GetLatestReleaseUrl',
     'file_offset': 8520, 'header_size': 12, 'il_offset': 9, 'il_size': 38,
     'il_sha256': '33387af7a5b18cf1aeb198de4aeae65ba3c7055d6ab773e09dfae17477f178d2',
     'old_token': 0x70000601, 'old_literal': 'https://api.github.com/repos/Ekyso/Cinderbox/releases/latest',
     'replacement': 'update_api'},
    {'token': '0x060000bb', 'name': 'Cinderbox.Launcher.Updates.UpdatesAdapter.OnBindViewHolder',
     'file_offset': 10604, 'header_size': 12, 'il_offset': 98, 'il_size': 208,
     'il_sha256': 'e03cb0ad5fbf0ebd1f699a355caa693136cf0fb12c377493eb5180803a2d365b',
     'old_token': 0x700005B5, 'old_literal': 'Cinderbox', 'replacement': 'update_title'},
    {'token': '0x060000ed', 'name': 'Cinderbox.Launcher.Updates.UpdatesFragment.ShowLauncherCardOptions',
     'file_offset': 13736, 'header_size': 12, 'il_offset': 139, 'il_size': 152,
     'il_sha256': '9192dd408def873e2c87d422287af3e1a8ddc41753f356d1f7702d981c21f220',
     'old_token': 0x700005B5, 'old_literal': 'Cinderbox', 'replacement': 'update_title'},
)
REPLACEMENTS = {'saves': 'SavesCloud', 'update_api': UPDATE_API, 'update_title': UPDATE_TITLE}
CORE_SOURCE_SHA256 = '7fc2ef0841701f53f093f36c751c510bc1aed4565c64f10e81e39341c4ba4833'
CORE_SOURCE_SIZE = 399872
CORE_SOURCE_MVID = '56b534b1-0f07-44f6-b6d2-ba5b0cc842dd'
CORE_UPDATE_METHODS = (
    {'token': '0x060000b4', 'name': 'Cinderbox.Updates.UpdatesCache..ctor',
     'file_offset': 5284, 'header_size': 12, 'il_offset': 40, 'il_size': 80,
     'il_sha256': '13984730382b6b61e1ac8094034ab182c976a84cab95ae6ff22b4ec4840ff19d',
     'old_token': 0x700003E6, 'old_literal': 'updates.json', 'replacement': 'update_cache'},
    {'token': '0x060000dd', 'name': 'Cinderbox.Updates.UpdatesController.OnLauncherCardClicked',
     'file_offset': 8272, 'header_size': 12, 'il_offset': 38, 'il_size': 112,
     'il_sha256': '99ba4e8bbce4411fbb9a3cac986f6d9c350edfc5b9019f3e693982a2348287c2',
     'old_token': 0x70000630, 'old_literal': 'https://github.com/Ekyso/Cinderbox/releases/latest',
     'replacement': 'update_web'},
)


def require(value, message):
    if not value:
        raise ValueError(message)


def align(value: int, boundary: int) -> int:
    require(boundary > 0 and boundary & (boundary - 1) == 0, 'Invalid PE alignment')
    return (value + boundary - 1) & -boundary


def encode_compressed_uint(value: int) -> bytes:
    require(0 <= value <= 0x1FFFFFFF, 'Compressed metadata integer out of range')
    if value <= 0x7F:
        return bytes([value])
    if value <= 0x3FFF:
        return bytes([(value >> 8) | 0x80, value & 0xFF])
    return bytes([(value >> 24) | 0xC0, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF])


def encode_user_string(value: str) -> bytes:
    literal = value.encode('utf-16-le')
    special = any(ord(c) > 0xFF or 1 <= ord(c) <= 8 or 14 <= ord(c) <= 31 or
                  ord(c) in (0x27, 0x2D, 0x7F) for c in value)
    return encode_compressed_uint(len(literal) + 1) + literal + bytes([int(special)])


def inspect_pe(data: bytes) -> dict:
    require(len(data) >= 128 and data[:2] == b'MZ', 'Not a PE image')
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    require(pe + 24 <= len(data) and data[pe:pe + 4] == b'PE\0\0', 'Invalid PE header')
    count = struct.unpack_from('<H', data, pe + 6)[0]
    opt_size = struct.unpack_from('<H', data, pe + 20)[0]
    opt = pe + 24
    require(opt + opt_size + count * 40 <= len(data), 'Truncated PE headers')
    magic = struct.unpack_from('<H', data, opt)[0]
    require(magic in (0x10B, 0x20B), 'Unsupported PE optional header')
    directory_start = opt + (96 if magic == 0x10B else 112)
    sections = []
    for index in range(count):
        offset = opt + opt_size + 40 * index
        virtual_size, virtual_address, raw_size, raw_offset = struct.unpack_from('<IIII', data, offset + 8)
        require(raw_offset + raw_size <= len(data), 'PE section exceeds file')
        sections.append({'name': data[offset:offset + 8].rstrip(b'\0').decode('ascii'),
                         'header_offset': offset, 'virtual_size': virtual_size,
                         'virtual_address': virtual_address, 'raw_size': raw_size,
                         'raw_offset': raw_offset,
                         'characteristics': struct.unpack_from('<I', data, offset + 36)[0]})

    def rva_offset(rva: int, size: int = 1) -> int:
        candidates = [section['raw_offset'] + rva - section['virtual_address'] for section in sections
                      if section['virtual_address'] <= rva and
                      rva + size <= section['virtual_address'] + section['raw_size']]
        require(len(candidates) == 1, 'RVA is not uniquely file-backed')
        return candidates[0]

    cli_rva, cli_size = struct.unpack_from('<II', data, directory_start + 14 * 8)
    require(cli_size >= 72, 'Missing CLI header')
    cli = rva_offset(cli_rva, 72)
    meta_rva, meta_size = struct.unpack_from('<II', data, cli + 8)
    meta_offset = rva_offset(meta_rva, meta_size)
    require(data[meta_offset:meta_offset + 4] == b'BSJB', 'Missing CLI metadata root')
    version_length = struct.unpack_from('<I', data, meta_offset + 12)[0]
    cursor = meta_offset + 16 + version_length
    require(cursor + 4 <= meta_offset + meta_size, 'Invalid metadata version length')
    stream_count = struct.unpack_from('<H', data, cursor + 2)[0]
    cursor += 4
    streams = {}
    for _ in range(stream_count):
        require(cursor + 9 <= meta_offset + meta_size, 'Truncated metadata stream header')
        relative, size = struct.unpack_from('<II', data, cursor)
        end = data.find(b'\0', cursor + 8, min(cursor + 40, meta_offset + meta_size))
        require(end >= 0 and relative + size <= meta_size, 'Invalid metadata stream')
        name = data[cursor + 8:end].decode('ascii')
        require(name not in streams, 'Duplicate metadata stream')
        streams[name] = {'offset': relative, 'size': size, 'header_offset': cursor - meta_offset}
        cursor = align(end + 1, 4)
    require({'#US', '#GUID', '#~'}.issubset(streams), 'Required CLI streams are missing')
    require(cursor <= meta_offset + min(s['offset'] for s in streams.values()), 'Stream data overlaps headers')
    ranges = sorted((s['offset'], s['offset'] + s['size']) for s in streams.values())
    require(all(first[1] <= second[0] for first, second in zip(ranges, ranges[1:])), 'Metadata streams overlap')
    return {'pe_offset': pe, 'optional_offset': opt, 'directory_offset': directory_start,
            'sections': sections, 'cli_offset': cli, 'metadata_offset': meta_offset,
            'metadata_size': meta_size, 'metadata_rva': meta_rva, 'streams': streams,
            'section_alignment': struct.unpack_from('<I', data, opt + 32)[0],
            'file_alignment': struct.unpack_from('<I', data, opt + 36)[0]}


def read_user_string(data: bytes, pe: dict, token: int) -> str:
    require(token >> 24 == 0x70, 'Not a user-string token')
    stream = pe['streams']['#US']
    relative = token & 0xFFFFFF
    require(relative < stream['size'], 'User-string token exceeds #US')
    start = pe['metadata_offset'] + stream['offset'] + relative
    first = data[start]
    if first < 0x80:
        size, prefix = first, 1
    elif first & 0xC0 == 0x80:
        size, prefix = ((first & 0x3F) << 8) | data[start + 1], 2
    else:
        require(first & 0xE0 == 0xC0, 'Invalid compressed user-string length')
        size, prefix = ((first & 0x1F) << 24) | int.from_bytes(data[start + 1:start + 4], 'big'), 4
    require(size >= 1 and relative + prefix + size <= stream['size'] and (size - 1) % 2 == 0, 'Invalid #US entry')
    return data[start + prefix:start + prefix + size - 1].decode('utf-16-le')


def _patch_managed(data: bytes, *, source_sha256: str, source_size: int, source_mvid: str,
                   sites: list[dict], replacements: dict[str, str]) -> tuple[bytes, dict]:
    """Accept only the pinned original DLL and change exact verified operands."""
    require(len(data) == source_size and hashlib.sha256(data).hexdigest() == source_sha256,
            'Unsupported assembly; require the original pinned 0.8.1 assembly')
    pe = inspect_pe(data)
    flags = struct.unpack_from('<I', data, pe['cli_offset'] + 16)[0]
    require(flags == 1 and struct.unpack_from('<II', data, pe['cli_offset'] + 64) == (0, 0),
            'Require unsigned IL-only assembly without native header')
    metadata = data[pe['metadata_offset']:pe['metadata_offset'] + pe['metadata_size']]
    us = pe['streams']['#US']
    records = bytearray()
    tokens = {}
    for key, value in replacements.items():
        tokens[key] = 0x70000000 | (us['size'] + len(records))
        records.extend(encode_user_string(value))
    require(us['size'] + len(records) <= 0xFFFFFF, '#US token width would overflow')
    addition = bytes(records) + b'\0' * (-len(records) % 4)
    token = tokens.get('saves', next(iter(tokens.values())))
    insert_at = us['offset'] + us['size']
    relocated = bytearray(metadata[:insert_at] + addition + metadata[insert_at:])
    for name, stream in pe['streams'].items():
        header = stream['header_offset']
        if name == '#US':
            struct.pack_into('<I', relocated, header + 4, stream['size'] + len(records))
        elif stream['offset'] >= insert_at:
            struct.pack_into('<I', relocated, header, stream['offset'] + len(addition))
    last = max(pe['sections'], key=lambda s: s['raw_offset'] + s['raw_size'])
    require(last is pe['sections'][-1] and last['raw_offset'] + last['raw_size'] == len(data),
            'Require final PE section at end of file, without overlay')
    raw_start = align(len(data), pe['file_alignment'])
    rva = last['virtual_address'] + raw_start - last['raw_offset']
    virtual_size = raw_start - last['raw_offset'] + len(relocated)
    raw_size = align(virtual_size, pe['file_alignment'])
    output = bytearray(data + b'\0' * (raw_start - len(data)) + relocated)
    output.extend(b'\0' * (last['raw_offset'] + raw_size - len(output)))
    struct.pack_into('<II', output, pe['cli_offset'] + 8, rva, len(relocated))
    struct.pack_into('<I', output, last['header_offset'] + 8, virtual_size)
    struct.pack_into('<I', output, last['header_offset'] + 16, raw_size)
    # Metadata must remain mapped; .reloc was originally discardable.
    struct.pack_into('<I', output, last['header_offset'] + 36, last['characteristics'] & ~0x02000000)
    initialized = struct.unpack_from('<I', data, pe['optional_offset'] + 8)[0]
    struct.pack_into('<I', output, pe['optional_offset'] + 8, initialized + raw_size - last['raw_size'])
    struct.pack_into('<I', output, pe['optional_offset'] + 56,
                     align(last['virtual_address'] + virtual_size, pe['section_alignment']))
    methods = []
    for method in sites:
        il = method['file_offset'] + method['header_size']
        require(hashlib.sha256(data[il:il + method['il_size']]).hexdigest() == method['il_sha256'],
                'Pinned method IL hash differs')
        opcode = il + method['il_offset']
        old_token = method['old_token']
        new_token = tokens[method['replacement']]
        require(read_user_string(data, pe, old_token) == method['old_literal'], 'Pinned source literal differs')
        require(data[opcode] == 0x72 and struct.unpack_from('<I', data, opcode + 1)[0] == old_token,
                'Pinned ldstr instruction differs')
        struct.pack_into('<I', output, opcode + 1, new_token)
        methods.append(dict(method, operand_offset=opcode + 1,
                            old_user_string_token=f'0x{old_token:08x}',
                            new_user_string_token=f'0x{new_token:08x}',
                            patched_il_sha256=hashlib.sha256(output[il:il + method['il_size']]).hexdigest()))
    result = bytes(output)
    verified = inspect_pe(result)
    for key, value in replacements.items():
        require(read_user_string(result, verified, tokens[key]) == value, 'Relocated #US read-back failed: ' + key)
    for name, stream in pe['streams'].items():
        current = verified['streams'][name]
        first = data[pe['metadata_offset'] + stream['offset']:pe['metadata_offset'] + stream['offset'] + stream['size']]
        second = result[verified['metadata_offset'] + current['offset']:verified['metadata_offset'] + current['offset'] + current['size']]
        require(second[:len(first)] == first, f'Original {name} stream changed')
        if name != '#US':
            require(second == first, f'Unrelated {name} stream changed')
    return result, {
        'source_sha256': source_sha256, 'output_sha256': hashlib.sha256(result).hexdigest(),
        'source_bytes': len(data), 'output_bytes': len(result), 'mvid': source_mvid,
        'metadata_tables_byte_identical': True, 'mvid_preserved': True,
        'all_method_rvas_and_tokens_preserved': True, 'modified_methods': methods,
        'old_literal': sites[0]['old_literal'], 'new_literal': replacements[sites[0]['replacement']],
        'new_user_string_token': f'0x{token:08x}',
        'appended_user_strings': {key: {'value': value, 'token': f'0x{tokens[key]:08x}'} for key, value in replacements.items()},
        'appended_metadata_bytes': len(addition),
        'update_source': {'repository': UPDATE_REPOSITORY, 'api': UPDATE_API, 'smapi_source_changed': False},
        'metadata_relocated_to_rva': rva, 'metadata_bytes': len(relocated),
        'extended_section': last['name'],
        'scope': 'Only the verified Saves getter/initializer and cloud-edition update-source ldstr operands; no global string replacement.',
    }


def patch_managed(data: bytes) -> tuple[bytes, dict]:
    sites = [dict(m, old_token=OLD_STRING_TOKEN, old_literal='Saves', replacement='saves') for m in METHODS] + list(UPDATE_METHODS)
    return _patch_managed(data, source_sha256=SOURCE_SHA256, source_size=SOURCE_SIZE,
                          source_mvid=SOURCE_MVID, sites=sites, replacements=REPLACEMENTS)


def patch_core_updates(data: bytes) -> tuple[bytes, dict]:
    result, report = _patch_managed(data, source_sha256=CORE_SOURCE_SHA256, source_size=CORE_SOURCE_SIZE,
                                   source_mvid=CORE_SOURCE_MVID, sites=list(CORE_UPDATE_METHODS),
                                   replacements={'update_cache': 'updates-cloud.json', 'update_web': UPDATE_WEB})
    report['scope'] = 'Only the verified cloud-edition update-cache filename and launcher-card release fallback ldstr; mod cache unchanged.'
    return result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--core-updates', action='store_true', help='Patch the pinned Cinderbox.Core.dll release fallback')
    args = parser.parse_args()
    require(args.source.resolve() != args.output.resolve(), 'Do not overwrite the original assembly')
    output, report = (patch_core_updates if args.core_updates else patch_managed)(args.source.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(output)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
