"""In-memory negative checks plus reads of the pinned original artifact."""
import io
import struct
import unittest
import warnings
import zipfile
from pathlib import Path

import verify_host as host


ORIGINAL = Path(__file__).resolve().parents[2] / "Cinderbox-v0.8.1.apk"


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as output:
        for name, data in entries:
            output.writestr(name, data)
    stream.seek(0)
    return zipfile.ZipFile(stream)


class Lz4Tests(unittest.TestCase):
    def test_literals(self):
        self.assertEqual(host.lz4_block(b"\x30ABC", 3), b"ABC")

    def test_extended_literals(self):
        self.assertEqual(host.lz4_block(b"\xf0\0" + b"x" * 15, 15), b"x" * 15)

    def test_overlapping_match(self):
        self.assertEqual(host.lz4_block(b"\x11A\x01\0", 6), b"AAAAAA")

    def test_malformed_inputs_fail(self):
        for data, size in ((b"\x30AB", 3), (b"\x10A\0\0", 5), (b"\xf0", 15), (b"\x30ABC", 4), (b"\x11A\x01\0", 5), (b"", 0), (b"", 128 * 1024 * 1024 + 1)):
            with self.subTest(data=data, size=size), self.assertRaises(host.VerificationError):
                host.lz4_block(data, size)


class ZipComparisonTests(unittest.TestCase):
    def compare(self, before, after, baseline=False):
        with archive(before) as source, archive(after) as target:
            return host.compare_zip_payloads(source, target, baseline)

    def test_unchanged_payloads(self):
        result = self.compare([("assets/a", b"same")], [("assets/a", b"same")])
        self.assertTrue(result["ok"])

    def test_all_protected_categories_reject_changes(self):
        for name in ("resources.arsc", "res/a.xml", "assets/a", "classes.dex", "nested/other.DEX", host.STORE_MEMBER, "lib/arm64-v8a/libother.so"):
            with self.subTest(name=name):
                result = self.compare([(name, b"before")], [(name, b"after")])
                self.assertFalse(result["ok"])
                self.assertEqual(result["unexpected_changed_members"], [name])

    def test_only_manifest_and_native_exempt_in_renamed_mode(self):
        before = [("AndroidManifest.xml", b"old"), (host.NATIVE_MEMBER, b"old")]
        after = [("AndroidManifest.xml", b"new"), (host.NATIVE_MEMBER, b"new")]
        self.assertTrue(self.compare(before, after)["ok"])
        self.assertFalse(self.compare(before, after, baseline=True)["ok"])

    def test_signature_changes_are_explicitly_exempt(self):
        before = [("classes.dex", b"same"), ("META-INF/OLD.SF", b"old")]
        after = [("classes.dex", b"same"), ("META-INF/NEW.RSA", b"new"), ("META-INF/MANIFEST.MF", b"new")]
        self.assertTrue(self.compare(before, after, baseline=True)["ok"])
        for name in ("META-INF/services/foo.SF", "assets/x.RSA", "META-INF/not-signature.txt"):
            with self.subTest(name=name):
                self.assertFalse(self.compare([], [(name, b"extra")])["ok"])

    def test_added_and_missing_non_signature_members_fail(self):
        result = self.compare([("old", b"old")], [("new", b"new")])
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing_members"], ["old"])
        self.assertEqual(result["added_members"], ["new"])

    def test_duplicate_zip_names_fail(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with self.assertRaises(host.VerificationError):
                self.compare([("a", b"1")], [("a", b"1"), ("a", b"2")])


@unittest.skipUnless(ORIGINAL.is_file(), "pinned original APK is unavailable")
class PinnedArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with zipfile.ZipFile(ORIGINAL) as original:
            cls.native = original.read(host.NATIVE_MEMBER)
            cls.manifest = original.read("AndroidManifest.xml")
            cls.store = original.read(host.STORE_MEMBER)

    def test_exact_patch_and_relocation_contract(self):
        patched, report = host.patch_native_identity(self.native)
        self.assertEqual(len(patched), len(self.native))
        self.assertEqual(report["allowed_span"], {"offset": 0x106BBB, "size": 18})
        self.assertEqual(report["changed_byte_offsets"], list(range(0x106BBF, 0x106BC3)))
        self.assertEqual(patched[0x106BBB:0x106BBB + 19], b"com.sync.cinderbox\0")
        self.assertEqual(report["target"]["relocation_addend"], "0x106bbb")
        self.assertEqual(self.native[0x106BBB:0x106BBB + 19], b"com.game.cinderbox\0")

    def test_already_patched_and_unrelated_native_mutation_fail(self):
        patched, _ = host.patch_native_identity(self.native)
        changed = self.native[:-1] + bytes([self.native[-1] ^ 1])
        for data in (patched, changed):
            with self.assertRaises(host.VerificationError):
                host.patch_native_identity(data)

    def test_relocation_addend_and_type_are_checked(self):
        report = host.inspect_native_identity(self.native, host.SOURCE_PACKAGE)
        position = int(report["relocation_file_offset"], 16)
        for relative_offset, fmt, value in ((16, "<q", 0x106BBC), (8, "<Q", 1026), (8, "<Q", (1 << 32) | 1027)):
            changed = bytearray(self.native)
            struct.pack_into(fmt, changed, position + relative_offset, value)
            with self.subTest(relative_offset=relative_offset, value=value), self.assertRaises(host.VerificationError):
                host.inspect_native_identity(bytes(changed), host.SOURCE_PACKAGE)

    def test_native_nul_terminator_is_checked(self):
        changed = bytearray(self.native)
        changed[host.NATIVE_STRING_OFFSET + 18] = 1
        with self.assertRaises(host.VerificationError):
            host.inspect_native_identity(bytes(changed), host.SOURCE_PACKAGE)

    def test_manifest_original_identity(self):
        self.assertEqual(host.manifest_package(self.manifest), host.SOURCE_PACKAGE)

    def test_malformed_manifest_fails(self):
        for data in (self.manifest[:-1], b"invalid", self.manifest[:8]):
            with self.assertRaises(host.VerificationError):
                host.manifest_package(data)

    def test_all_managed_entries_are_decoded_and_hashed(self):
        report = host.managed_store_hashes(self.store)
        self.assertEqual(report["entry_count"], 257)
        self.assertEqual(report["compressed_entries"], 256)
        self.assertEqual(len(report["entries"]), 257)
        entries = {entry["name"]: entry for entry in report["entries"]}
        self.assertEqual(entries["Cinderbox.dll"]["sha256"], "9803e9dc6d67281e60ce892ea87ecb6aedabac02236d328edc4a1c1ea6798d48")
        self.assertEqual(entries["metadata/StardewModdingAPI.resources.dll"]["encoding"], "uncompressed")

    def test_store_header_tamper_fails(self):
        changed = bytearray(self.store)
        struct.pack_into("<I", changed, 0x4000 + 8, 256)
        with self.assertRaises(host.VerificationError):
            host.managed_store_hashes(bytes(changed))


if __name__ == "__main__":
    unittest.main()
