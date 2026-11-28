"""Prepare explicit public/local inputs for a source checkout.

Does not install tools, sign an APK, read account data, or copy any game files.
Downloads occur only with --download-host or --download-zxing.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request
import zipfile

REPOSITORY = Path(__file__).resolve().parents[1]
WORKSPACE = REPOSITORY / "integration"
PROJECT = WORKSPACE / "Cinderbox-Cloud"
HOST_SHA256 = "3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b"
HOST_URL = "https://github.com/Ekyso/Cinderbox/releases/download/0.8.1/Cinderbox-v0.8.1.apk"
HOST = WORKSPACE / "Cinderbox-v0.8.1.apk"
MAVEN = "https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/"


def sha(data: bytes, algorithm: str = "sha256") -> str:
    return hashlib.new(algorithm, data).hexdigest()


def write_once(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("Existing input differs; leave it intact: " + path.name)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(data)


def download(url: str, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Cinderbox-Cloud-source-build"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Public build input exceeds its size limit")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--apk", type=Path, help="Locally obtained original Cinderbox 0.8.1 APK")
    host.add_argument("--download-host", action="store_true", help="Download the pinned public upstream APK")
    parser.add_argument("--extract-test-assembly", action="store_true", help="Extract the two pinned launcher DLLs for managed-patch tests")
    parser.add_argument("--smapi-directory", type=Path, help="Local deployed SMAPI 4.5.2.5 reference directory")
    parser.add_argument("--download-zxing", action="store_true", help="Fetch pinned ZXing 3.5.3 JAR and POM with Maven checksum verification")
    args = parser.parse_args()
    result = {}
    if args.apk or args.download_host:
        data = args.apk.resolve(strict=True).read_bytes() if args.apk else download(HOST_URL, 128 * 1024 * 1024)
        if sha(data) != HOST_SHA256:
            raise ValueError("Unsupported host APK; original 0.8.1 SHA256 is required")
        write_once(HOST, data)
        result["host_sha256"] = HOST_SHA256
    if args.extract_test_assembly:
        data = HOST.read_bytes()
        if sha(data) != HOST_SHA256:
            raise ValueError("Pinned host APK is required before assembly extraction")
        sys.path.insert(0, str(PROJECT / "tools"))
        from patch_store import extract_assemblies
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assemblies = extract_assemblies(archive.read("lib/arm64-v8a/libassembly-store.so"), ["Cinderbox.dll", "Cinderbox.Core.dll"])
        expected = {"Cinderbox.dll": "9803e9dc6d67281e60ce892ea87ecb6aedabac02236d328edc4a1c1ea6798d48",
                    "Cinderbox.Core.dll": "7fc2ef0841701f53f093f36c751c510bc1aed4565c64f10e81e39341c4ba4833"}
        if any(sha(assemblies[name]) != digest for name, digest in expected.items()):
            raise ValueError("Extracted launcher assembly differs from the pinned input")
        for name, assembly in assemblies.items():
            write_once(WORKSPACE / ".integration-analysis/managed" / name, assembly)
        result["test_assembly_sha256"] = expected
    if args.smapi_directory:
        reference_directory = args.smapi_directory.resolve(strict=True)
        references = {}
        for name in ("StardewModdingAPI.dll", "SMAPI.Toolkit.CoreInterfaces.dll"):
            reference = reference_directory / name
            if reference.is_symlink() or not reference.is_file():
                raise ValueError("Missing regular SMAPI reference: " + name)
            data = reference.read_bytes()
            write_once(PROJECT / "evidence/deployed-runtime/smapi-internal" / name, data)
            references[name] = sha(data)
        result["local_smapi_reference_sha256"] = references
    if args.download_zxing:
        records = []
        for suffix in ("jar", "pom"):
            name = "core-3.5.3." + suffix
            algorithm = "sha256"
            try:
                checksum = download(MAVEN + name + ".sha256", 4096).decode("ascii").strip().split()[0]
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                algorithm = "sha1"
                checksum = download(MAVEN + name + ".sha1", 4096).decode("ascii").strip().split()[0]
            expected_length = 64 if algorithm == "sha256" else 40
            if len(checksum) != expected_length or any(c not in "0123456789abcdefABCDEF" for c in checksum):
                raise ValueError("Invalid Maven checksum")
            data = download(MAVEN + name, 4 * 1024 * 1024)
            if sha(data, algorithm) != checksum.lower():
                raise ValueError("ZXing Maven checksum differs")
            directory = WORKSPACE / ".tools/gradle-cache/caches/modules-2/files-2.1/com.google.zxing/core/3.5.3" / sha(data, "sha1")
            write_once(directory / name, data)
            records.append({"name": name, "sha256": sha(data)})
        result["zxing"] = records
    print(json.dumps({"ok": True, "prepared": result}, indent=2))


if __name__ == "__main__":
    main()
