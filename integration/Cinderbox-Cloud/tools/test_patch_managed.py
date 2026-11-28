from pathlib import Path
import hashlib
import struct
import unittest
import zipfile

import patch_managed as managed
import patch_store as store
import verify_host

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / '.integration-analysis/managed/Cinderbox.dll'
CORE_SOURCE = ROOT / '.integration-analysis/managed/Cinderbox.Core.dll'
APK = ROOT / 'Cinderbox-v0.8.1.apk'


@unittest.skipUnless(SOURCE.is_file(), 'Pinned original Cinderbox.dll is unavailable')
class ManagedPatchTests(unittest.TestCase):
    def test_only_verified_il_operands_and_loader_headers_change(self):
        data = SOURCE.read_bytes()
        output, report = managed.patch_managed(data)
        first, second = managed.inspect_pe(data), managed.inspect_pe(output)
        self.assertEqual(report['output_sha256'], hashlib.sha256(output).hexdigest())
        self.assertEqual(managed.read_user_string(data, first, 0x700015A4), 'Saves')
        new_token = int(report['new_user_string_token'], 16)
        self.assertEqual(managed.read_user_string(output, second, new_token), 'SavesCloud')
        self.assertEqual(first['metadata_size'] + report['appended_metadata_bytes'], second['metadata_size'])
        permitted = set()
        for offset, size in [(first['cli_offset'] + 8, 8),
                             (first['optional_offset'] + 8, 4),
                             (first['optional_offset'] + 56, 4),
                             (first['sections'][-1]['header_offset'] + 8, 4),
                             (first['sections'][-1]['header_offset'] + 16, 4),
                             (first['sections'][-1]['header_offset'] + 36, 4)]:
            permitted.update(range(offset, offset + size))
        for method in report['modified_methods']:
            permitted.update(range(method['operand_offset'], method['operand_offset'] + 4))
        actual = {offset for offset in range(len(data)) if data[offset] != output[offset]}
        self.assertTrue(actual.issubset(permitted))
        self.assertEqual(len(report['modified_methods']), 5)
        self.assertEqual(report['update_source']['repository'], 'Yiluo2333/Cinderbox')
        self.assertFalse(report['update_source']['smapi_source_changed'])
        for method in report['modified_methods']:
            target = int(method['new_user_string_token'], 16)
            self.assertEqual(managed.read_user_string(output, second, target), managed.REPLACEMENTS[method['replacement']])
        for name in first['streams']:
            a, b = first['streams'][name], second['streams'][name]
            before = data[first['metadata_offset'] + a['offset']:first['metadata_offset'] + a['offset'] + a['size']]
            after = output[second['metadata_offset'] + b['offset']:second['metadata_offset'] + b['offset'] + b['size']]
            self.assertEqual(after[:len(before)], before)
            if name != '#US':
                self.assertEqual(after, before)
        # Old metadata stays byte-identical in its original .text range too.
        start, size = first['metadata_offset'], first['metadata_size']
        self.assertEqual(output[start:start + size], data[start:start + size])

    def test_unknown_or_already_changed_inputs_fail_closed(self):
        data = SOURCE.read_bytes()
        tampered = bytearray(data)
        tampered[89752] ^= 1
        for candidate in (b'', bytes(tampered), managed.patch_managed(data)[0]):
            with self.assertRaises(ValueError):
                managed.patch_managed(candidate)


class UserStringEncodingTests(unittest.TestCase):
    def test_compressed_uint_boundaries(self):
        for value, expected in [(0, b'\x00'), (127, b'\x7f'), (128, b'\x80\x80'),
                                (16383, b'\xbf\xff'), (16384, b'\xc0\x00\x40\x00'),
                                (0x1FFFFFFF, b'\xdf\xff\xff\xff')]:
            self.assertEqual(managed.encode_compressed_uint(value), expected)
        for value in (-1, 0x20000000):
            with self.assertRaises(ValueError):
                managed.encode_compressed_uint(value)

    def test_user_string_roundtrip_prefixes_and_terminal(self):
        for value in ('', 'SavesCloud', managed.UPDATE_API, managed.UPDATE_TITLE,
                      'x' * 63, 'x' * 64, 'x' * 8191, 'x' * 8192):
            record = managed.encode_user_string(value)
            image = b'\0' + record
            fake = {'metadata_offset': 0, 'streams': {'#US': {'offset': 0, 'size': len(image)}}}
            self.assertEqual(managed.read_user_string(image, fake, 0x70000001), value)
        self.assertEqual(managed.encode_user_string('SavesCloud')[-1], 0)
        self.assertEqual(managed.encode_user_string(managed.UPDATE_TITLE)[-1], 1)
        self.assertEqual(managed.encode_user_string('updates-cloud.json')[-1], 1)


@unittest.skipUnless(CORE_SOURCE.is_file(), 'Pinned original Cinderbox.Core.dll is unavailable')
class CoreUpdatePatchTests(unittest.TestCase):
    def test_exact_fallback_and_cache_operands_preserve_metadata(self):
        data = CORE_SOURCE.read_bytes()
        output, report = managed.patch_core_updates(data)
        before, after = managed.inspect_pe(data), managed.inspect_pe(output)
        self.assertEqual(report['source_sha256'], managed.CORE_SOURCE_SHA256)
        self.assertEqual(len(report['modified_methods']), 2)
        allowed = set()
        for offset, size in [(before['cli_offset'] + 8, 8), (before['optional_offset'] + 8, 4),
                             (before['optional_offset'] + 56, 4),
                             (before['sections'][-1]['header_offset'] + 8, 4),
                             (before['sections'][-1]['header_offset'] + 16, 4),
                             (before['sections'][-1]['header_offset'] + 36, 4)]:
            allowed.update(range(offset, offset + size))
        expected = {'update_cache': 'updates-cloud.json', 'update_web': managed.UPDATE_WEB}
        for method in report['modified_methods']:
            offset = method['operand_offset']
            allowed.update(range(offset, offset + 4))
            token = struct.unpack_from('<I', output, offset)[0]
            self.assertEqual(managed.read_user_string(output, after, token), expected[method['replacement']])
        self.assertTrue({i for i in range(len(data)) if data[i] != output[i]}.issubset(allowed))
        for name, stream in before['streams'].items():
            current = after['streams'][name]
            original = data[before['metadata_offset'] + stream['offset']:before['metadata_offset'] + stream['offset'] + stream['size']]
            patched = output[after['metadata_offset'] + current['offset']:after['metadata_offset'] + current['offset'] + current['size']]
            self.assertEqual(patched[:len(original)], original)
            if name != '#US':
                self.assertEqual(patched, original)

    def test_core_patch_rejects_host_or_changed_input(self):
        data = CORE_SOURCE.read_bytes()
        for candidate in (b'', data[:-1], managed.patch_core_updates(data)[0], SOURCE.read_bytes()):
            with self.assertRaises(ValueError):
                managed.patch_core_updates(candidate)


@unittest.skipUnless(SOURCE.is_file() and CORE_SOURCE.is_file() and APK.is_file(), 'Pinned input files are unavailable')
class StorePatchTests(unittest.TestCase):
    def test_appended_raw_pe_preserves_all_other_entries_and_elf_layout(self):
        with zipfile.ZipFile(APK) as archive:
            image = archive.read(verify_host.STORE_MEMBER)
        replacement, _ = managed.patch_managed(SOURCE.read_bytes())
        core_replacement, _ = managed.patch_core_updates(CORE_SOURCE.read_bytes())
        replacements = {'Cinderbox.dll': replacement, 'Cinderbox.Core.dll': core_replacement}
        output, report = store.patch_store(image, replacements)
        before, after = verify_host.managed_store_hashes(image), verify_host.managed_store_hashes(output)
        self.assertEqual(report['payload_section_index'], 10)
        self.assertEqual(after['store_offset'], 0x4000)
        self.assertEqual(before['entry_count'], after['entry_count'])
        for a, b in zip(before['entries'], after['entries'], strict=True):
            if a['name'] in replacements:
                self.assertEqual(b['sha256'], hashlib.sha256(replacements[a['name']]).hexdigest())
                self.assertEqual(b['encoding'], 'uncompressed')
            else:
                self.assertEqual(a, b)
        old, new = store._layout(image), store._layout(output)
        self.assertEqual(old['elf']['segments'], new['elf']['segments'])
        self.assertEqual(old['elf']['sections'][:10], new['elf']['sections'][:10])
        self.assertEqual(new['elf']['sections'][10]['offset'], 0x4000)
        self.assertEqual(new['elf']['sections'][10]['alignment'], 0x4000)
        self.assertEqual(store.extract_assemblies(output, ['Cinderbox.dll'])['Cinderbox.dll'], replacement)
        self.assertEqual(store.extract_assemblies(output, ['Cinderbox.Core.dll'])['Cinderbox.Core.dll'], core_replacement)
        # Insertion does not replace or recompress the old compressed PE bytes.
        edit = report['replacements'][0]
        offset = 0x4000 + edit['old_data_offset']
        self.assertEqual(image[offset:offset + edit['old_packed_size']], output[offset:offset + edit['old_packed_size']])
        with self.assertRaises(ValueError):
            store.patch_store(image, {'not-an-assembly.dll': replacement})


if __name__ == '__main__':
    unittest.main()
