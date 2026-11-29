"""Build the identity-only Cinderbox host gate; never labels it a cloud implementation."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import zipfile

SOURCE_SHA256 = '3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b'
NATIVE_ENTRY = 'lib/arm64-v8a/libxamarin-app.so'
PACKAGE = 'com.sync.cinderbox'
ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT.parent / '.tools'


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def run(command: list[str], *, env: dict[str, str] | None = None) -> str:
    completed = subprocess.run(command, cwd=ROOT, env=env, text=True,
                               encoding='utf-8', errors='replace',
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if completed.returncode:
        raise RuntimeError(f'{Path(command[0]).name} exited {completed.returncode}:\n{completed.stdout}')
    return completed.stdout


def signing_material(java_home: Path, *, require_existing: bool = False) -> tuple[Path, Path]:
    folder = ROOT / 'signing'
    if require_existing and not all((folder / name).is_file() for name in
                                    ('cinderbox-cloud-local.p12', 'cinderbox-cloud-local.password')):
        raise RuntimeError('Release signing identity is missing. Restore the original key and password; no new certificate will be generated.')
    folder.mkdir(parents=True, exist_ok=True)
    keystore = folder / 'cinderbox-cloud-local.p12'
    password_file = folder / 'cinderbox-cloud-local.password'
    if keystore.exists() != password_file.exists():
        raise RuntimeError('Incomplete signing material. Restore the matching key/password; do not rotate automatically.')
    if not keystore.exists():
        password = secrets.token_urlsafe(36)
        with password_file.open('x', encoding='ascii', newline='\n') as output:
            output.write(password + '\n')
        environment = dict(os.environ)
        environment['CINDERBOX_CLOUD_STORE_PASSWORD'] = password
        try:
            run([str(java_home / 'bin/keytool.exe'), '-genkeypair',
                 '-keystore', str(keystore), '-storetype', 'PKCS12',
                 '-storepass:env', 'CINDERBOX_CLOUD_STORE_PASSWORD',
                 '-keypass:env', 'CINDERBOX_CLOUD_STORE_PASSWORD',
                 '-alias', 'cinderbox-cloud', '-keyalg', 'RSA', '-keysize', '3072',
                 '-validity', '10000', '-dname', 'CN=Cinderbox Cloud Local Development,OU=Local Builds',
                 '-noprompt'], env=environment)
        except Exception:
            # Preserve any created key. Never risk silently issuing a replacement identity.
            raise
    return keystore, password_file


RELEASE_CERT_SHA256 = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'


def release_signing_material(java_home: Path) -> tuple[Path, Path]:
    key, password = signing_material(java_home, require_existing=True)
    completed = subprocess.run([str(java_home / 'bin/keytool.exe'), '-exportcert',
        '-keystore', str(key), '-alias', 'cinderbox-cloud',
        '-storepass:file', str(password)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if completed.returncode or hashlib.sha256(completed.stdout).hexdigest() != RELEASE_CERT_SHA256:
        raise RuntimeError('Release signing certificate differs from the existing cloud.8 identity; refusing to build an incompatible update.')
    return key, password


def is_old_signature(name: str) -> bool:
    upper = name.upper()
    return upper == 'META-INF/MANIFEST.MF' or (
        upper.startswith('META-INF/') and '/' not in upper[len('META-INF/'):]
        and upper.endswith(('.SF', '.RSA', '.DSA', '.EC'))
    )


def build(source: Path) -> dict:
    from axml import patch_manifest
    from verify_host import patch_native_identity

    source = source.resolve(strict=True)
    actual_source_digest = digest(source)
    if actual_source_digest != SOURCE_SHA256:
        raise RuntimeError(f'Unsupported input APK SHA-256: {actual_source_digest}')
    java_home = TOOLS / 'jdk-17.0.21.1+2'
    build_tools = TOOLS / 'android-sdk/build-tools/35.0.0'
    for executable in [java_home / 'bin/java.exe', java_home / 'bin/keytool.exe',
                       build_tools / 'zipalign.exe', build_tools / 'lib/apksigner.jar']:
        if not executable.is_file():
            raise FileNotFoundError(executable)
    output_directory = ROOT / 'dist'
    work = ROOT / 'build/host'
    evidence = ROOT / 'evidence'
    for folder in [output_directory, work, evidence]:
        folder.mkdir(parents=True, exist_ok=True)
    unsigned = work / 'identity-unsigned.apk'
    aligned = work / 'identity-aligned.apk'
    signed = output_directory / 'Cinderbox-Cloud-0.8.1-host-smoke.apk'
    removed_signatures = []
    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(unsigned, 'w', allowZip64=True) as target:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError('Duplicate APK entry names; refusing ambiguous patch.')
        manifest, manifest_report = patch_manifest(archive.read('AndroidManifest.xml'))
        native, native_report = patch_native_identity(archive.read(NATIVE_ENTRY))
        for original_info in archive.infolist():
            if is_old_signature(original_info.filename):
                removed_signatures.append(original_info.filename)
                continue
            data = manifest if original_info.filename == 'AndroidManifest.xml' else (
                native if original_info.filename == NATIVE_ENTRY else archive.read(original_info))
            info = copy.copy(original_info)
            target.writestr(info, data)
    run([str(build_tools / 'zipalign.exe'), '-f', '-P', '16', '4', str(unsigned), str(aligned)])
    keystore, password_file = signing_material(java_home)
    run([str(java_home / 'bin/java.exe'), '-jar', str(build_tools / 'lib/apksigner.jar'), 'sign',
         '--ks', str(keystore), '--ks-key-alias', 'cinderbox-cloud',
         '--ks-pass', f'file:{password_file}',
         '--out', str(signed), str(aligned)])
    signature_result = run([str(java_home / 'bin/java.exe'), '-jar',
                            str(build_tools / 'lib/apksigner.jar'), 'verify',
                            '--verbose', '--print-certs', str(signed)])
    (evidence / 'host-signature.txt').write_text(signature_result, encoding='utf-8')
    alignment_result = run([str(build_tools / 'zipalign.exe'), '-c', '-P', '16', '4', str(signed)])
    verification_output = run([sys.executable, str(ROOT / 'tools/verify_host.py'), str(source), str(signed)])
    (evidence / 'host-static-verification.json').write_text(verification_output, encoding='utf-8')
    verification = json.loads(verification_output)
    aapt_output = run([str(build_tools / 'aapt.exe'), 'dump', 'badging', str(signed)])
    if f"package: name='{PACKAGE}'" not in aapt_output:
        raise RuntimeError('aapt did not resolve the intended package identity.')
    (evidence / 'host-badging.txt').write_text(aapt_output, encoding='utf-8')
    manifest_output = run([str(build_tools / 'aapt.exe'), 'dump', 'xmltree', str(signed), 'AndroidManifest.xml'])
    (evidence / 'host-manifest.txt').write_text(manifest_output, encoding='utf-8')
    result = {
        'stage': 'identity-only-host-gate',
        'cloud_features_implemented': False,
        'runtime_verified': False,
        'package': PACKAGE,
        'source_apk': str(source), 'source_sha256': actual_source_digest,
        'artifact': str(signed), 'artifact_sha256': digest(signed),
        'artifact_bytes': signed.stat().st_size,
        'manifest_patch': manifest_report, 'native_patch': native_report,
        'removed_original_signatures': removed_signatures,
        'signature_verified': True, 'zip_alignment_verified': True,
        'static_verification': verification,
        'runtime_note': 'Not a completed cloud-sync application. Device/game gates must be recorded separately.',
    }
    (evidence / 'host-build.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    (output_directory / 'SHA256SUMS-host.txt').write_text(f"{result['artifact_sha256']}  {signed.name}\n", encoding='ascii')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT.parent / 'Cinderbox-v0.8.1.apk')
    arguments = parser.parse_args()
    result = build(arguments.source)
    print(json.dumps({key: result[key] for key in [
        'stage', 'cloud_features_implemented', 'package', 'artifact', 'artifact_sha256',
        'artifact_bytes', 'signature_verified', 'zip_alignment_verified']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
