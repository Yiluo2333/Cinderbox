"""Pinned-APK resource branding, strict negative cases, and independent aapt checks.

Run: python -B -m unittest discover -s tools -p test_patch_resources.py -v
Original-APK/aapt checks explicitly skip when their external inputs are absent.
No account, device, signing material, or persistent APK is touched.
"""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest
import zipfile

import patch_resources as resources


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'Cinderbox-v0.8.1.apk'
SOURCE_APK_SHA256 = '3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b'
AAPT = ROOT.parent / '.tools/android-sdk/build-tools/35.0.0/aapt.exe'
EXPECTED_TARGETS = {
    0x7F0F0021: ('app_name', 1, '星露云盒'),
    0x7F0F004A: ('home_credits_description', 13, '星露云盒的维护者、原作者与贡献者'),
    0x7F0F006D: ('home_version', 13, '星露云盒 v{0} | SMAPI {1}'),
    0x7F0F0124: ('permission_denied_message', 13, None),
    0x7F0F0125: ('permission_description', 13, None),
    0x7F0F012B: ('permission_reinstall_message', 1, None),
    0x7F0F0164: ('setup_choice_description', 13, None),
    0x7F0F01A2: ('updates_cinderbox_available', 13, None),
}


def changed_word(data: bytes, offset: int, value: int) -> bytes:
    result = bytearray(data)
    struct.pack_into('<I', result, offset, value)
    return bytes(result)


def flipped(data: bytes, offset: int) -> bytes:
    result = bytearray(data)
    result[offset] ^= 1
    return bytes(result)


class ResourcePatchBoundaryTests(unittest.TestCase):
    def test_public_api_rejects_unpinned_inputs_and_types(self):
        for value in (None, bytearray(), '', b'', b'not a resource table', b'\0' * 20):
            with self.subTest(value=repr(value)), self.assertRaises(resources.ResourcePatchError):
                resources.patch_resources(value)
        for left, right in ((None, b''), (b'', None), (bytearray(), b'')):
            with self.assertRaises(resources.ResourcePatchError):
                resources.verify_resources(left, right)

    def test_chunk_reader_rejects_zero_overrun_unaligned_and_truncated_chunks(self):
        for value in (b'\0' * 8, struct.pack('<HHI', 1, 8, 12),
                      struct.pack('<HHI', 1, 9, 12) + b'\0' * 4,
                      struct.pack('<HHI', 1, 8, 9) + b'\0', b'\0' * 7):
            with self.subTest(value=value), self.assertRaises(resources.ResourcePatchError):
                resources._chunks(value, 0, len(value))

    def test_locale_labels_do_not_change_configuration_bytes(self):
        config = bytearray(64)
        struct.pack_into('<I', config, 0, 64)
        self.assertEqual(resources._locale(bytes(config)), 'default')
        config[8:12] = b'zhCN'
        self.assertEqual(resources._locale(bytes(config)), 'zh-rCN')
        # Packed numeric region 419 (Latin America).
        config[8:12] = bytes((ord('e'), ord('s'), 0xA4, 0x24))
        self.assertEqual(resources._locale(bytes(config)), 'es-r419')


@unittest.skipUnless(SOURCE.is_file(), 'Pinned original Cinderbox APK is not available')
class OriginalApkResourcePatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_APK_SHA256:
            raise AssertionError('Original APK is not the pinned Cinderbox 0.8.1 distribution')
        with zipfile.ZipFile(SOURCE) as archive:
            cls.before = archive.read('resources.arsc')
            cls.manifest = archive.read('AndroidManifest.xml')
        cls.after, cls.report = resources.patch_resources(cls.before)
        cls.old, cls.new = resources._parse(cls.before), resources._parse(cls.after)

    def test_pinned_digest_size_and_append_footprint(self):
        self.assertEqual(hashlib.sha256(self.before).hexdigest(), resources.SOURCE_SHA256)
        self.assertEqual(len(self.before), 1304376)
        self.assertEqual(hashlib.sha256(self.after).hexdigest(),
                         '060651df3fffcbd290b8a24d77a4c2b405f37936090c3e75cd66765b1b50b436')
        self.assertEqual(len(self.after), 1310608)
        self.assertEqual(self.report['appended_bytes'], 6232)
        self.assertEqual(self.report['modified_value_count'], 78)
        self.assertEqual(self.report['target_configuration_count'], 80)
        self.assertEqual(self.report['modified_resource_count'], 8)
        self.assertEqual(len(self.report['appended_strings']), 54)
        self.assertEqual(self.report['source_gate'], 'exact_original_sha256')

    def test_whitelist_configurations_templates_and_placeholder_preservation(self):
        self.assertEqual(set(resources.TARGETS), set(EXPECTED_TARGETS))
        before = {(e.resource_id, e.config): e for e in self.old.entries}
        after = {(e.resource_id, e.config): e for e in self.new.entries}
        self.assertEqual(set(before), set(after))
        counts = Counter()
        for identity, old in before.items():
            new = after[identity]
            self.assertEqual(old.name, new.name)
            if old.resource_id not in EXPECTED_TARGETS:
                self.assertEqual(old.text, new.text)
                self.assertEqual(old.string_index, new.string_index)
                continue
            name, _, fixed = EXPECTED_TARGETS[old.resource_id]
            counts[old.resource_id] += 1
            self.assertEqual(old.name, name)
            self.assertEqual(new.text, fixed if fixed is not None else old.text.replace('Cinderbox', '星露云盒'))
            self.assertEqual(re.findall(r'\{[^{}]*\}', old.text), re.findall(r'\{[^{}]*\}', new.text))
            if old.text == new.text:
                self.assertEqual(old.string_index, new.string_index)
            else:
                self.assertGreaterEqual(new.string_index, 10087)
        self.assertEqual(counts, Counter({key: value[1] for key, value in EXPECTED_TARGETS.items()}))

    def test_japanese_korean_unbranded_translations_and_fallbacks_remain_intact(self):
        old = {(e.resource_id, resources._locale(e.config)): e for e in self.old.entries}
        new = {(e.resource_id, resources._locale(e.config)): e for e in self.new.entries}
        for language in ('ja', 'ko'):
            before, after = old[(0x7F0F0125, language)], new[(0x7F0F0125, language)]
            self.assertNotIn('Cinderbox', before.text)
            self.assertEqual(before.text, after.text)
            self.assertEqual(before.string_index, after.string_index)
        self.assertEqual({resources._locale(e.config) for e in self.new.entries if e.resource_id == 0x7F0F0021}, {'default'})
        self.assertNotIn((0x7F0F012B, 'zh'), new)
        self.assertEqual(len(self.report['unchanged_target_configurations']), 2)

    def test_old_pool_bytes_and_upstream_brand_resources_unchanged(self):
        self.assertEqual(self.new.pool.strings[:10087], self.old.pool.strings)
        self.assertEqual(self.new.pool.string_data[:len(self.old.pool.string_data)], self.old.pool.string_data)
        self.assertEqual(self.new.pool.style_offsets, self.old.pool.style_offsets)
        self.assertEqual(self.new.pool.style_data, self.old.pool.style_data)
        self.assertEqual(self.old.pool.get(931), 'Cinderbox')
        protected = {e.resource_id for e in self.old.entries if e.resource_id not in EXPECTED_TARGETS}
        self.assertEqual(protected, {0x7F0F004F, 0x7F0F0058, 0x7F0F0101, 0x7F0F0119})
        for entry in self.new.entries:
            if entry.resource_id in protected:
                self.assertIn('Cinderbox', entry.text)

    def test_only_global_pool_root_size_and_approved_data_words_differ(self):
        # Undo only the allowed four-byte value indices, replace only the global
        # pool, restore root size, then require complete original byte identity.
        restored = bytearray(self.after)
        for edit in self.report['modified_values']:
            struct.pack_into('<I', restored, edit['data_offset_after'], edit['old_string_index'])
        start = self.old.pool_chunk.offset
        end = start + len(self.new.pool_chunk.original)
        restored = bytearray(restored[:start] + self.old.pool_chunk.original + restored[end:])
        struct.pack_into('<I', restored, 4, len(self.before))
        self.assertEqual(bytes(restored), self.before)

    def test_idempotence_and_recomputed_exact_verification(self):
        again, report = resources.patch_resources(self.after)
        self.assertIs(again, self.after)
        self.assertTrue(report['idempotent'])
        self.assertFalse(report['changed'])
        verified = resources.verify_resources(self.before, self.after)
        self.assertTrue(verified['verified'])
        self.assertTrue(verified['expected_bytes_recomputed'])
        self.assertFalse(verified['non_whitelisted_changes'])
        self.assertTrue(resources.verify_resources(self.after, self.after)['verified'])
        with self.assertRaises(resources.ResourcePatchError):
            resources.verify_resources(self.before, self.before)

    def test_changed_originals_and_noncanonical_idempotent_inputs_are_rejected(self):
        candidates = (self.before[:-1], self.before + b'\0' * 4,
                      flipped(self.before, self.old.pool_chunk.offset + self.old.pool_chunk.header_size),
                      changed_word(self.before, self.old.entries[0].data_offset, 0),
                      flipped(self.after, len(self.after) - 1))
        for value in candidates:
            with self.subTest(digest=hashlib.sha256(value).hexdigest()):
                with self.assertRaises(resources.ResourcePatchError):
                    resources.patch_resources(value)
                with self.assertRaises(resources.ResourcePatchError):
                    resources.verify_resources(value, self.after)

    def test_negative_tampering_in_every_allowed_and_forbidden_region(self):
        target = next(e for e in self.new.entries if e.resource_id == 0x7F0F0021)
        protected = next(e for e in self.new.entries if e.resource_id == 0x7F0F0058)
        app_offset = self.new.pool.offsets[target.string_index]
        app_bytes = self.new.pool_chunk.offset + struct.unpack_from('<I', self.new.pool_chunk.original, 20)[0] + app_offset
        candidates = {
            'target value selects wrong new string': changed_word(self.after, target.data_offset, target.string_index + 1),
            'unrelated upstream value changed': changed_word(self.after, protected.data_offset, target.string_index),
            'target value type changed': flipped(self.after, target.data_offset - 1),
            'configuration changed': flipped(self.after, target.data_offset - 100),
            'old global string payload changed': flipped(self.after, self.new.pool_chunk.offset + struct.unpack_from('<I', self.new.pool_chunk.original, 20)[0] + 100),
            'appended brand bytes changed': flipped(self.after, app_bytes + 2),
            'global string count changed': flipped(self.after, self.new.pool_chunk.offset + 8),
            'package header changed': flipped(self.after, self.new.pool_chunk.offset + len(self.new.pool_chunk.original) + 8),
            'root header changed': flipped(self.after, 8),
            'truncated after image': self.after[:-4],
            'extra trailing bytes': self.after + b'\0' * 4,
        }
        for label, candidate in candidates.items():
            with self.subTest(label=label):
                with self.assertRaises(resources.ResourcePatchError):
                    resources.verify_resources(self.before, candidate)
                with self.assertRaises(resources.ResourcePatchError):
                    resources.patch_resources(candidate)

    def test_additional_unused_string_is_rejected_despite_unchanged_visible_values(self):
        parsed = resources._parse(self.after)
        parsed.pool.intern('UNAPPROVED unused global string')
        pool_bytes = parsed.pool.to_bytes()
        start, size = parsed.pool_chunk.offset, len(parsed.pool_chunk.original)
        result = bytearray(self.after[:start] + pool_bytes + self.after[start + size:])
        struct.pack_into('<I', result, 4, len(result))
        with self.assertRaises(resources.ResourcePatchError):
            resources.verify_resources(self.before, bytes(result))

    def test_parser_rejects_malformed_resource_structure_without_hash_gate(self):
        root = resources._chunks(self.before, 12, len(self.before))
        package = next(chunk for chunk in root if chunk.type == resources.PACKAGE)
        children = resources._chunks(self.before, package.offset + package.header_size,
                                     package.offset + len(package.original))
        string_type = next(c for c in children if c.type == resources.TYPE and c.original[8] == 15)
        target = next(e for e in self.old.entries if e.resource_id == 0x7F0F0021)
        cases = [
            changed_word(self.before, 4, len(self.before) - 4),
            changed_word(self.before, 8, 2),
            changed_word(self.before, self.old.pool_chunk.offset + 20, 0xFFFFFFFC),
            changed_word(self.before, string_type.offset + 20, 12),
            changed_word(self.before, string_type.offset + 12, 0xFFFFFFFF),
            changed_word(self.before, string_type.offset + string_type.header_size + 0x21 * 4, 0xFFFFFFF0),
            changed_word(self.before, target.data_offset - 4, 0x03010008),
        ]
        sparse = bytearray(self.before)
        sparse[string_type.offset + 9] = 1
        cases.append(bytes(sparse))
        for value in cases:
            with self.subTest(digest=hashlib.sha256(value).hexdigest()), self.assertRaises(ValueError):
                resources._parse(value)


@unittest.skipUnless(SOURCE.is_file() and AAPT.is_file(), 'Original APK or Android aapt is not available')
class AaptResourceBrandingTests(OriginalApkResourcePatchTests):
    # Do not inherit and rerun the byte-level cases; set below to only the aapt cases.
    @classmethod
    def setUpClass(cls):
        OriginalApkResourcePatchTests.setUpClass.__func__(cls)
        cls.temporary = tempfile.TemporaryDirectory(prefix='starcloud-resource-verification-')
        cls.probe = Path(cls.temporary.name) / 'resource-probe.apk'
        with zipfile.ZipFile(cls.probe, 'w') as archive:
            archive.writestr('AndroidManifest.xml', cls.manifest)
            archive.writestr('resources.arsc', cls.after)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def aapt(self, *args):
        result = subprocess.run([str(AAPT), *map(str, args)], capture_output=True, text=True,
                                encoding='utf-8', errors='strict', timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr.strip(), result.stderr)
        return result.stdout

    def test_aapt_resolves_brand_and_preserves_original_resource_package(self):
        badging = self.aapt('dump', 'badging', self.probe)
        self.assertIn("package: name='com.game.cinderbox'", badging)
        labels = [line for line in badging.splitlines() if line.startswith('application-label')]
        self.assertGreater(len(labels), 1)
        self.assertTrue(all(line.split(':', 1)[1] == "'星露云盒'" for line in labels))

    def test_aapt_independently_diffs_every_resource_and_configuration(self):
        before = self.aapt('dump', '--values', 'resources', SOURCE).splitlines()
        after = self.aapt('dump', '--values', 'resources', self.probe).splitlines()
        self.assertEqual(len(before), len(after))
        resource_pattern = re.compile(r'^\s+resource (0x[0-9a-f]{8}) [^:]+:[^:]+: ')
        current, changed_headers, changed_values, counts = None, 0, 0, Counter()
        for old, new in zip(before, after):
            match = resource_pattern.match(old)
            if match:
                current = int(match.group(1), 16)
            if old == new:
                continue
            self.assertIn(current, EXPECTED_TARGETS, (current, old, new))
            if match:
                self.assertEqual(re.sub(r'd=0x[0-9a-f]+', 'd=INDEX', old),
                                 re.sub(r'd=0x[0-9a-f]+', 'd=INDEX', new))
                changed_headers += 1
            else:
                self.assertTrue(old.strip().startswith('(string8) '), (old, new))
                fixed = EXPECTED_TARGETS[current][2]
                expected = old.replace('Cinderbox', '星露云盒') if fixed is None else '          (string8) "' + fixed + '"'
                self.assertEqual(new, expected)
                changed_values += 1
                counts[current] += 1
        self.assertEqual(changed_headers, 78)
        self.assertEqual(changed_values, 78)
        self.assertEqual(counts, Counter({rid: value[1] - (2 if rid == 0x7F0F0125 else 0)
                                        for rid, value in EXPECTED_TARGETS.items()}))


# Share setup without duplicating all inherited tests in discovery.
for _name in tuple(OriginalApkResourcePatchTests.__dict__):
    if _name.startswith('test_'):
        setattr(AaptResourceBrandingTests, _name, None)


if __name__ == '__main__':
    unittest.main()
