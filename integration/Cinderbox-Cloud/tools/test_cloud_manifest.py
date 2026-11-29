"""Lossless identity-plus-cloud manifest regression and optional built-APK checks."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import hashlib
import struct
import subprocess
import unittest
import zipfile

import axml
import cloud_manifest
from test_axml import _fixture

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'Cinderbox-v0.8.1.apk'
UNSIGNED = ROOT / 'build/cloud/cloud-unsigned.apk'
AAPT = ROOT.parent / '.tools/android-sdk/build-tools/35.0.0/aapt.exe'
PREFIX = 'com.sync.cinderbox.cloud.'
EXPECTED = {'CloudService': 'service',
            'CloudJobService': 'service', 'CloudWakeReceiver': 'receiver'}
REQUIRED_PERMISSIONS = {'android.permission.' + name for name in (
    'RECEIVE_BOOT_COMPLETED', 'FOREGROUND_SERVICE', 'FOREGROUND_SERVICE_DATA_SYNC',
    'WAKE_LOCK', 'POST_NOTIFICATIONS')}


def value(node, name):
    item = node.attribute(name)
    return item.value if item else None


def semantic(node):
    return (node.tag, node.namespace,
            tuple((a.namespace, a.name, a.resource_id, a.data_type, a.data, a.value,
                   a.raw_value, a.name_index, a.namespace_index, a.raw_index) for a in node.attributes),
            tuple(semantic(child) for child in node.children), tuple(node.cdata))


def launcher_names(document):
    found = []
    for node in document.nodes:
        if node.tag not in ('activity', 'activity-alias'):
            continue
        for intent in node.children:
            if intent.tag != 'intent-filter':
                continue
            actions = {value(n, 'name') for n in intent.children if n.tag == 'action'}
            categories = {value(n, 'name') for n in intent.children if n.tag == 'category'}
            if 'android.intent.action.MAIN' in actions and 'android.intent.category.LAUNCHER' in categories:
                found.append(value(node, 'name'))
    return found


class CloudManifestFixtureTests(unittest.TestCase):
    def test_notification_permission_is_unique_root_scoped_and_unbounded(self):
        for utf8 in (False, True):
            with self.subTest(utf8=utf8):
                base, _ = axml.patch_manifest(_fixture(utf8=utf8, styles=True))
                before = axml.BinaryXmlDocument.parse(base)
                encoded, _ = cloud_manifest.add_cloud_components(base)
                after = axml.BinaryXmlDocument.parse(encoded)
                notification = [n for n in after.nodes if n.tag == 'uses-permission'
                                and value(n, 'name') == 'android.permission.POST_NOTIFICATIONS']
                self.assertEqual(len(notification), 1)
                permission = notification[0]
                self.assertIn(permission, after.root.children)
                self.assertIsNone(permission.namespace)
                self.assertEqual(len(permission.attributes), 1)
                self.assertIsNone(permission.attribute('maxSdkVersion'))
                self.assertEqual(permission.attribute('name').namespace, axml.ANDROID_NS)
                self.assertEqual(permission.attribute('name').data_type, axml.TYPE_STRING)
                self.assertEqual(permission.attribute('name').resource_id, 0x01010003)
                app = next(n for n in after.nodes if n.tag == 'application')
                self.assertLess(permission.chunk_index, app.chunk_index)
                old_perms = [value(n, 'name') for n in before.root.children if n.tag == 'uses-permission']
                perms = [value(n, 'name') for n in after.root.children if n.tag == 'uses-permission']
                self.assertEqual(Counter(perms), Counter(old_perms) +
                                 Counter({p: 1 for p in REQUIRED_PERMISSIONS - set(old_perms)}))

    def test_existing_notification_permission_is_preserved_without_duplication(self):
        for utf8 in (False, True):
            with self.subTest(utf8=utf8):
                base, _ = axml.patch_manifest(_fixture(utf8=utf8, extra_permissions=(
                    'android.permission.POST_NOTIFICATIONS', 'android.permission.INTERNET')))
                before = axml.BinaryXmlDocument.parse(base)
                encoded, _ = cloud_manifest.add_cloud_components(base)
                after = axml.BinaryXmlDocument.parse(encoded)
                for old in (n for n in before.nodes if n.tag == 'uses-permission'):
                    matching = [n for n in after.nodes if n.tag == 'uses-permission'
                                and value(n, 'name') == value(old, 'name')]
                    self.assertEqual(len(matching), 1)
                    self.assertEqual(semantic(matching[0]), semantic(old))

    def test_utf8_and_utf16_fixtures_preserve_native_chunks_and_provider(self):
        for utf8 in (False, True):
            with self.subTest(utf8=utf8):
                base, _ = axml.patch_manifest(_fixture(utf8=utf8, styles=True))
                before = axml.BinaryXmlDocument.parse(base)
                encoded, _ = cloud_manifest.add_cloud_components(base)
                after = axml.BinaryXmlDocument.parse(encoded)
                self.assertEqual(after.pool.utf8, utf8)
                self.assertEqual(after.pool.strings[:len(before.pool.strings)], before.pool.strings)
                self.assertEqual(after.pool.style_offsets, before.pool.style_offsets)
                self.assertEqual(after.pool.style_data, before.pool.style_data)
                self.assertEqual([semantic(n) for n in before.nodes if n.tag == 'provider'],
                                 [semantic(n) for n in after.nodes if n.tag == 'provider'])
                old_unknown = [c.original for c in before.chunks if c.type == 0x7777]
                self.assertEqual(old_unknown, [c.original for c in after.chunks if c.type == 0x7777])

    def test_original_package_and_repeat_additions_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Identity'):
            cloud_manifest.add_cloud_components(_fixture())
        base, _ = axml.patch_manifest(_fixture())
        encoded, _ = cloud_manifest.add_cloud_components(base)
        with self.assertRaisesRegex(ValueError, 'already present'):
            cloud_manifest.add_cloud_components(encoded)

    def test_conflicting_android_attribute_resource_id_rejected(self):
        base, _ = axml.patch_manifest(_fixture())
        d = axml.BinaryXmlDocument.parse(base)
        index = d.pool.strings.index('name')
        d.resource_ids[index] = 0x01010010  # 'exported', not 'name'
        mapping = next(c for c in d.chunks if c.type == axml.RES_XML_RESOURCE_MAP_TYPE)
        mapping.changed = bytearray(struct.pack('<HHI', axml.RES_XML_RESOURCE_MAP_TYPE, 8,
            8 + 4 * len(d.resource_ids)) + struct.pack(f'<{len(d.resource_ids)}I', *d.resource_ids))
        with self.assertRaisesRegex(ValueError, 'Conflicting resource id'):
            cloud_manifest.add_cloud_components(d.to_bytes())


@unittest.skipUnless(SOURCE.is_file(), 'Pinned original APK unavailable')
class OriginalCloudManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != '3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b':
            raise ValueError('Original APK digest mismatch')
        with zipfile.ZipFile(SOURCE) as archive:
            cls.identity_bytes, _ = axml.patch_manifest(archive.read('AndroidManifest.xml'))
        cls.cloud_bytes, cls.report = cloud_manifest.add_cloud_components(cls.identity_bytes)
        cls.before = axml.BinaryXmlDocument.parse(cls.identity_bytes)
        cls.after = axml.BinaryXmlDocument.parse(cls.cloud_bytes)

    def test_exact_cloud_components_and_application_parent(self):
        app = next(n for n in self.after.nodes if n.tag == 'application')
        added = {value(n, 'name'): n for n in self.after.nodes
                 if isinstance(value(n, 'name'), str) and value(n, 'name').startswith(PREFIX)}
        self.assertEqual(set(added), {PREFIX + name for name in EXPECTED})
        for suffix, tag in EXPECTED.items():
            node = added[PREFIX + suffix]
            self.assertEqual(node.tag, tag)
            self.assertIn(node, app.children)
            self.assertEqual(value(node, 'process'), ':cloud')
            self.assertEqual(node.children, [])
            self.assertIsNone(value(node, 'enabled'))  # Default enabled; no hidden disabled component.
            if suffix=='CloudService':
                self.assertEqual(value(node,'foregroundServiceType'),1)
                self.assertEqual(node.attribute('foregroundServiceType').data_type,axml.TYPE_INT_HEX)
        self.assertEqual(set(self.report['components']), set(added))

    def test_component_privacy_and_jobservice_bind_permission(self):
        for node in self.after.nodes:
            name = value(node, 'name')
            if name not in {PREFIX + n for n in EXPECTED}:
                continue
            self.assertEqual(node.attribute('exported').data_type, axml.TYPE_INT_BOOLEAN)
            if name == PREFIX + 'CloudJobService':
                self.assertIs(value(node, 'exported'), True)
                self.assertEqual(value(node, 'permission'), 'android.permission.BIND_JOB_SERVICE')
            else:
                self.assertIs(value(node, 'exported'), False)
                self.assertIsNone(value(node, 'permission'))

    def test_one_original_launcher_and_no_new_boot_receiver(self):
        before, after = launcher_names(self.before), launcher_names(self.after)
        self.assertEqual(len(before), 1)
        self.assertEqual(after, before)
        self.assertNotIn(PREFIX + 'CloudActivity', after)
        old_receivers = [semantic(n) for n in self.before.nodes if n.tag == 'receiver']
        new_receivers = [semantic(n) for n in self.after.nodes if n.tag == 'receiver' and value(n, 'name') != PREFIX + 'CloudWakeReceiver']
        self.assertEqual(new_receivers, old_receivers)
        perms = [value(n, 'name') for n in self.after.root.children if n.tag == 'uses-permission']
        self.assertEqual(perms.count('android.permission.RECEIVE_BOOT_COMPLETED'), 1)
        old_perms = [value(n, 'name') for n in self.before.root.children if n.tag == 'uses-permission']
        required=REQUIRED_PERMISSIONS
        self.assertTrue(required.issubset(perms))
        self.assertEqual(Counter(perms), Counter(old_perms) + Counter({p:1 for p in required-set(old_perms)}))
        notification = next(n for n in self.after.root.children if n.tag == 'uses-permission'
                            and value(n, 'name') == 'android.permission.POST_NOTIFICATIONS')
        self.assertEqual(len(notification.attributes), 1)
        self.assertIsNone(notification.attribute('maxSdkVersion'))

    def test_provider_metadata_and_original_chunks_unchanged(self):
        for tag in ('provider', 'meta-data'):
            self.assertEqual([semantic(n) for n in self.after.nodes if n.tag == tag],
                             [semantic(n) for n in self.before.nodes if n.tag == tag])
        excluded = {axml.RES_STRING_POOL_TYPE, axml.RES_XML_RESOURCE_MAP_TYPE}
        original = [(c.type, c.data) for c in self.before.chunks if c.type not in excluded]
        incoming = iter((c.type, c.data) for c in self.after.chunks if c.type not in excluded)
        for expected in original:
            self.assertTrue(any(candidate == expected for candidate in incoming), 'Original AXML chunk was changed or reordered')

    def test_resource_map_and_added_attribute_order_are_android_consistent(self):
        self.assertEqual(self.after.resource_ids[:len(self.before.resource_ids)], self.before.resource_ids)
        self.assertEqual(self.after.pool.strings[:len(self.before.pool.strings)], self.before.pool.strings)
        for node in self.after.nodes:
            for attribute in node.attributes:
                if attribute.namespace == axml.ANDROID_NS and attribute.name in cloud_manifest.IDS:
                    self.assertEqual(attribute.resource_id, cloud_manifest.IDS[attribute.name])
                    self.assertEqual(self.after.resource_ids[attribute.name_index], attribute.resource_id)
            if value(node, 'name') in {PREFIX + n for n in EXPECTED}:
                ids = [a.resource_id for a in node.attributes]
                self.assertEqual(ids, sorted(ids))

    @unittest.skipUnless(UNSIGNED.is_file() and AAPT.is_file(), 'Built cloud APK or Android aapt unavailable')
    def test_built_unsigned_manifest_matches_and_aapt_accepts(self):
        with zipfile.ZipFile(UNSIGNED) as archive:
            self.assertEqual(archive.read('AndroidManifest.xml'), self.cloud_bytes)
        command = subprocess.run([str(AAPT), 'dump', 'xmltree', str(UNSIGNED), 'AndroidManifest.xml'],
                                 capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(command.returncode, 0, command.stderr)
        self.assertIn('com.sync.cinderbox', command.stdout)
        for name in EXPECTED:
            self.assertIn(PREFIX + name, command.stdout)
        self.assertIn('android.permission.BIND_JOB_SERVICE', command.stdout)
        self.assertIn('android.permission.POST_NOTIFICATIONS', command.stdout)
        badging = subprocess.run([str(AAPT), 'dump', 'badging', str(UNSIGNED)],
                                 capture_output=True, text=True, encoding='utf-8', errors='replace', check=True)
        self.assertIn("package: name='com.sync.cinderbox'", badging.stdout)
        self.assertIn("versionCode='113007'", badging.stdout)
        self.assertIn("versionName='0.8.1-cloud.7'", badging.stdout)
        self.assertEqual(badging.stdout.count('launchable-activity:'), 1)


if __name__ == '__main__':
    unittest.main()
