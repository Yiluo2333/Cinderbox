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
    def test_only_verified_il_spans_and_loader_headers_change(self):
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
        for method in report['instruction_patches']:
            permitted.update(range(method['patch_offset'], method['patch_offset'] + method['patch_size']))
        actual = {offset for offset in range(len(data)) if data[offset] != output[offset]}
        self.assertTrue(actual.issubset(permitted))
        self.assertEqual(len(report['modified_methods']), 7)
        self.assertEqual(len(report['instruction_patches']), 1)
        self.assertTrue(report['unchanged_original_bytes_verified'])
        self.assertEqual(report['update_source']['repository'], 'Yiluo2333/StardewCloudBox')
        self.assertEqual(managed.UPDATE_TITLE, '星露云盒')
        self.assertFalse(report['update_source']['smapi_source_changed'])
        for method in report['modified_methods']:
            target = int(method['new_user_string_token'], 16)
            self.assertEqual(managed.read_user_string(output, second, target), managed.REPLACEMENTS[method['replacement']])
        for method in report['modified_methods'] + report['instruction_patches']:
            start = method['file_offset'] + method['header_size']
            self.assertEqual(method['patched_il_sha256'],
                             hashlib.sha256(output[start:start + method['il_size']]).hexdigest())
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

    def test_home_removes_only_discord_item_and_keeps_credits(self):
        data = SOURCE.read_bytes()
        output, report = managed.patch_managed(data)
        patch = report['instruction_patches'][0]
        self.assertEqual(patch['token'], '0x06000443')
        self.assertEqual(patch['patch_offset'], 74753)
        self.assertEqual(patch['patch_size'], 7)
        start = patch['file_offset'] + patch['header_size']
        before = data[start:start + patch['il_size']]
        expected = bytearray(before)
        self.assertEqual(before[37:44], bytes.fromhex('061a6fab04000a'))
        expected[37:44] = b'\0' * 7
        self.assertEqual(output[start:start + patch['il_size']], bytes(expected))
        self.assertEqual(output[patch['file_offset']:start], data[patch['file_offset']:start])
        self.assertEqual(output[start + 44:start + 53], bytes.fromhex('061b6fab04000a062a'))

    def test_credits_rebrands_without_removing_any_project_or_special_thanks(self):
        data = SOURCE.read_bytes()
        output, report = managed.patch_managed(data)
        original, patched = managed.inspect_pe(data), managed.inspect_pe(output)
        sites = [item for item in report['modified_methods'] if item['token'] == '0x06000461']
        self.assertEqual(len(sites), 2)
        start = 78004 + 12
        expected = bytearray(data[start:start + 460])
        for site in sites:
            relative = site['operand_offset'] - start
            expected[relative:relative + 4] = struct.pack('<I', int(site['new_user_string_token'], 16))
        self.assertEqual(output[start:start + 460], bytes(expected))
        self.assertEqual(output[78004:start], data[78004:start])
        self.assertEqual(managed.REPLACEMENTS['credits_title'], '星露云盒 v')
        attribution = managed.REPLACEMENTS['credits_attribution']
        for value in ('项目维护与云存档集成：Yiluo2333', '原启动器 Cinderbox：Ekyso（Eky，@ekyso）',
                      '云存档核心来源：ObfuscatedVoid（Cinderbox Companion）'):
            self.assertIn(value, attribution)
        acknowledgments = {
            0x70001BA6: 'Stardew Valley by ConcernedApe',
            0x70001BE4: 'SMAPI by Pathoschild',
            0x70001C0E: 'SMAPI Launcher by NRT',
            0x70001C3A: 'MonoGame Framework',
            0x70001C60: 'Aki (@ashryyyver)',
            0x70001C84: 'Ariadne (@ariadne.xc)',
            0x70001CB0: 'Flugel (@flugel0694_75198)',
            0x70001CE6: 'Gen (@galaxy_turtle_genesys)',
            0x70001D20: 'Heath (@weepinwillowss)',
            0x70001D50: 'JJ (@gotakea_shower)',
            0x70001D7A: 'Kucing (@qucing)',
            0x70001D9C: 'Lia (@__lia)',
            0x70001DB6: 'Pharaohess (@pharaohess5494)',
            0x70001DF0: 'Shiorin (@suzu6462)',
            0x70001E18: 'Taro (@xiaorong04)',
            0x70001E3E: 'Wrath (@itsmewrath05)',
            0x70001E6A: 'Cinderbox community',
        }
        for token, literal in acknowledgments.items():
            self.assertEqual(managed.read_user_string(data, original, token), literal)
            self.assertEqual(managed.read_user_string(output, patched, token), literal)
            instruction = b'\x72' + struct.pack('<I', token)
            self.assertIn(instruction, data[start:start + 460])
            self.assertIn(instruction, output[start:start + 460])

    def test_instruction_patch_guards_reject_drift_bounds_overlap_and_resize(self):
        data = SOURCE.read_bytes()
        original = dict(managed.HOME_INSTRUCTION_PATCHES[0])

        def patch(instructions):
            return managed._patch_managed(
                data, source_sha256=managed.SOURCE_SHA256, source_size=managed.SOURCE_SIZE,
                source_mvid=managed.SOURCE_MVID, sites=list(managed.CREDITS_METHODS),
                replacements=managed.REPLACEMENTS, instruction_sites=tuple(instructions))

        for changes, message in (
            ({'il_sha256': '0' * 64}, 'Pinned method IL hash differs'),
            ({'old_bytes': '071a6fab04000a'}, 'Pinned instruction bytes differ'),
            ({'new_bytes': '000000000000'}, 'must preserve code size'),
            ({'old_bytes': '', 'new_bytes': ''}, 'must preserve code size'),
            ({'il_offset': -1}, 'exceeds method IL'),
            ({'il_offset': 47}, 'exceeds method IL'),
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, message):
                    patch([dict(original, **changes)])
        with self.assertRaisesRegex(ValueError, 'Pinned patch spans overlap'):
            patch([original, original])
        with self.assertRaisesRegex(ValueError, 'Pinned patch spans overlap'):
            managed._patch_managed(
                data, source_sha256=managed.SOURCE_SHA256, source_size=managed.SOURCE_SIZE,
                source_mvid=managed.SOURCE_MVID, sites=[managed.CREDITS_METHODS[0]] * 2,
                replacements=managed.REPLACEMENTS)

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
        for value in ('', 'SavesCloud', managed.UPDATE_API, managed.UPDATE_TITLE, managed.UPDATE_CACHE,
                      managed.REPLACEMENTS['credits_attribution'],
                      'x' * 63, 'x' * 64, 'x' * 8191, 'x' * 8192):
            record = managed.encode_user_string(value)
            image = b'\0' + record
            fake = {'metadata_offset': 0, 'streams': {'#US': {'offset': 0, 'size': len(image)}}}
            self.assertEqual(managed.read_user_string(image, fake, 0x70000001), value)
        self.assertEqual(managed.encode_user_string('SavesCloud')[-1], 0)
        self.assertEqual(managed.encode_user_string(managed.UPDATE_TITLE)[-1], 1)
        self.assertEqual(managed.encode_user_string(managed.UPDATE_CACHE)[-1], 1)


@unittest.skipUnless(CORE_SOURCE.is_file(), 'Pinned original Cinderbox.Core.dll is unavailable')
class CoreUpdatePatchTests(unittest.TestCase):
    def test_exact_fallback_and_cache_operands_preserve_metadata(self):
        data = CORE_SOURCE.read_bytes()
        output, report = managed.patch_core_updates(data)
        before, after = managed.inspect_pe(data), managed.inspect_pe(output)
        self.assertEqual(report['source_sha256'], managed.CORE_SOURCE_SHA256)
        self.assertEqual(len(report['modified_methods']), 3)
        allowed = set()
        for offset, size in [(before['cli_offset'] + 8, 8), (before['optional_offset'] + 8, 4),
                             (before['optional_offset'] + 56, 4),
                             (before['sections'][-1]['header_offset'] + 8, 4),
                             (before['sections'][-1]['header_offset'] + 16, 4),
                             (before['sections'][-1]['header_offset'] + 36, 4)]:
            allowed.update(range(offset, offset + size))
        expected = {'update_cache': 'updates-stardewcloudbox.json', 'update_web': managed.UPDATE_WEB,
                    'update_error_prefix': '检查星露云盒更新失败：'}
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

    def test_update_error_prefix_changes_only_the_verified_operand(self):
        data = CORE_SOURCE.read_bytes()
        output, report = managed.patch_core_updates(data)
        original, patched = managed.inspect_pe(data), managed.inspect_pe(output)
        sites = [method for method in report['modified_methods']
                 if method['replacement'] == 'update_error_prefix']
        self.assertEqual(len(sites), 1)
        site = sites[0]
        self.assertEqual(site['token'], '0x06000b27')
        self.assertEqual(site['operand_offset'], 118503)
        self.assertEqual(site['il_sha256'],
                         'a00dd56baaa3c3710b2b8121ca4788118204e0f0442b4de1e65363fb34576924')
        self.assertEqual(managed.read_user_string(data, original, 0x70005335),
                         'Failed to check Cinderbox updates: ')
        token = int(site['new_user_string_token'], 16)
        self.assertEqual(managed.read_user_string(output, patched, token), '检查星露云盒更新失败：')
        start, size = 118132 + 12, 429
        expected = bytearray(data[start:start + size])
        self.assertEqual(expected[358:363], bytes.fromhex('7235530070'))
        expected[359:363] = struct.pack('<I', token)
        self.assertEqual(output[start:start + size], bytes(expected))
        self.assertEqual(output[118132:start], data[118132:start])
        # Preserve the exception local, get_Message and Concat suffix exactly.
        self.assertEqual(output[start + 363:start + 375],
                         bytes.fromhex('110c6f7d00000a287e00000a'))
        for changes, message in (
            ({'il_sha256': '0' * 64}, 'Pinned method IL hash differs'),
            ({'old_token': 0x7000037C}, 'Pinned source literal differs'),
            ({'old_literal': 'Unexpected update error'}, 'Pinned source literal differs'),
            ({'il_offset': 359}, 'Pinned ldstr instruction differs'),
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, message):
                    managed._patch_managed(
                        data, source_sha256=managed.CORE_SOURCE_SHA256,
                        source_size=managed.CORE_SOURCE_SIZE, source_mvid=managed.CORE_SOURCE_MVID,
                        sites=[dict(site, **changes)],
                        replacements={'update_error_prefix': managed.UPDATE_ERROR_PREFIX})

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
