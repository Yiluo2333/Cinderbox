"""Release identity safety tests. No private signing material is inspected."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import axml
import build_host


class ReleaseIdentityTests(unittest.TestCase):
    def test_upgrade_identity_is_stable_and_numeric_version_is_newer(self):
        self.assertEqual(axml.NEW_PACKAGE, 'com.sync.cinderbox')
        self.assertEqual(axml.NEW_LABEL, '星露云盒')
        self.assertEqual(axml.NEW_VERSION_NAME, '1.0.0')
        self.assertEqual(axml.NEW_VERSION_CODE, 1000000)
        self.assertGreater(axml.NEW_VERSION_CODE, 113008)
        self.assertEqual(build_host.RELEASE_CERT_SHA256,
            'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611')

    def test_missing_release_key_does_not_generate_or_create_signing_folder(self):
        with TemporaryDirectory() as folder, mock.patch.object(build_host, 'ROOT', Path(folder)), \
                mock.patch.object(build_host, 'run') as command:
            with self.assertRaisesRegex(RuntimeError, 'no new certificate'):
                build_host.signing_material(Path('unused-jdk'), require_existing=True)
            self.assertFalse((Path(folder) / 'signing').exists())
            command.assert_not_called()

    def test_incomplete_release_material_fails_without_generating_key(self):
        with TemporaryDirectory() as folder, mock.patch.object(build_host, 'ROOT', Path(folder)), \
                mock.patch.object(build_host, 'run') as command:
            signing = Path(folder) / 'signing'
            signing.mkdir()
            (signing / 'cinderbox-cloud-local.password').write_text('fixture-only')
            with self.assertRaises(RuntimeError):
                build_host.signing_material(Path('unused-jdk'), require_existing=True)
            self.assertFalse((signing / 'cinderbox-cloud-local.p12').exists())
            command.assert_not_called()

    def test_other_certificate_cannot_be_used_for_release(self):
        with mock.patch.object(build_host, 'signing_material', return_value=(Path('fake.p12'), Path('fake.password'))), \
                mock.patch.object(build_host.subprocess, 'run', return_value=
                    mock.Mock(returncode=0, stdout=b'not-the-published-certificate')):
            with self.assertRaisesRegex(RuntimeError, 'differs'):
                build_host.release_signing_material(Path('unused-jdk'))


if __name__ == '__main__':
    unittest.main()
