"""Bind the 1.0.0 release to its current sources and observed verification.

Does not access account data, sign, install, authenticate or publish.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT.parent / 'Cinderbox-Publish'
VERSION, CODE = '1.0.0', 1000000
CERT = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'
OUT = ROOT / 'dist/DELIVERY-METADATA.json'
REVIEW_SOURCES = (
    'tools/build_host.py', 'tools/build_cloud.py', 'tools/verify_host.py',
    'tools/patch_managed.py', 'tools/patch_resources.py', 'tools/axml.py',
)
BRIDGE_REVIEW_SOURCES = (
    'cloud-android/src/com/sync/cinderbox/cloud/CloudPaths.java',
    'cloud-android/src/com/sync/cinderbox/cloud/CloudHooks.java',
)
SUPERSEDED_FOLDERS = (
    'stable-1.0.0-superseded-pre-bridge-branding',
    'stable-1.0.0-superseded-pre-error-branding',
)
FAILURE_FOLDERS = tuple(
    'stable-1.0.0-device-' + attempt + '-harness-assumptions'
    for attempt in ('initial', 'second', 'third', 'fourth')
)


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads((ROOT / path).read_text('utf-8-sig'))


def records(paths, prefix):
    return {p.relative_to(prefix).as_posix(): sha(p) for p in sorted(set(paths))}


def require_bound_file(name, expected, description):
    require(isinstance(name, str) and name, 'Missing bound path: ' + description)
    path = (ROOT / name).resolve()
    require(path.is_relative_to(ROOT.resolve()) and path.is_file(),
            'Missing or out-of-tree bound file: ' + description)
    require(isinstance(expected, str) and sha(path) == expected,
            'Bound evidence changed: ' + description)


def verify_evidence_bindings(review, device, tests):
    reviewed_sources = review.get('source_sha256')
    require(isinstance(reviewed_sources, dict) and set(reviewed_sources) == set(REVIEW_SOURCES),
            'Independent review source inventory incomplete or unexpected')
    for name, expected in reviewed_sources.items():
        require_bound_file(name, expected, 'independent reviewed source ' + name)
    bridge_sources = review.get('bridge_branding_source_sha256')
    require(isinstance(bridge_sources, dict) and set(bridge_sources) == set(BRIDGE_REVIEW_SOURCES),
            'Independent bridge branding source inventory incomplete or unexpected')
    for name, expected in bridge_sources.items():
        require_bound_file(name, expected, 'independent bridge branding source ' + name)
    require_bound_file('evidence/stable-1.0.0-independent/review.py',
                       review.get('review_script_sha256'), 'independent review script')
    require_bound_file('evidence/stable-1.0.0-device-smoke.py',
                       device.get('script_sha256'), 'device verification script')
    require_bound_file('evidence/stable-1.0.0-python-tests.txt',
                       tests.get('log_sha256'), 'complete Python test log')
    require_bound_file('evidence/run-stable-tests.py',
                       tests.get('runner_sha256'), 'complete Python test runner')
    initial_tests = read('evidence/stable-1.0.0-tests-initial-resource-result-contract.json')
    require(initial_tests.get('passed') is False and isinstance(initial_tests.get('exit_code'), int)
            and initial_tests['exit_code'] != 0,
            'Initial test failure record missing or replaced')
    require_bound_file('evidence/stable-1.0.0-python-tests-initial-resource-result-contract.txt',
                       initial_tests.get('log_sha256'), 'initial Python test failure log')


def collect_evidence():
    evidence = [ROOT / 'evidence' / name for name in (
        'cloud-build.json', 'cloud-signature.txt', 'cloud-badging.txt',
        'cloud-manifest.txt', 'core-tests-jvm.txt', 'network-build-tests.txt',
        'bridge-build-tests.txt', 'cloud-d8.txt', 'stable-1.0.0-full-build.txt',
        'stable-1.0.0-python-tests.txt', 'stable-1.0.0-tests.json',
        'run-stable-tests.py',
        'stable-1.0.0-device-smoke.py', 'stable-1.0.0-device-run.txt',
        'stable-1.0.0-python-tests-initial-resource-result-contract.txt',
        'stable-1.0.0-tests-initial-resource-result-contract.json',
    )]
    evidence.extend(ROOT / 'evidence' / folder / 'ARCHIVE.json' for folder in SUPERSEDED_FOLDERS)
    for path in evidence:
        require(path.is_file(), 'Missing delivery evidence: ' + path.name)
    for folder in ('stable-1.0.0-independent', 'stable-1.0.0-device', 'stable-1.0.0-bridge-migration') + FAILURE_FOLDERS:
        directory = ROOT / 'evidence' / folder
        require(directory.is_dir(), 'Missing evidence directory: ' + folder)
        required = ('result.json',)
        if folder in FAILURE_FOLDERS:
            runner = 'executed-runner.py' if folder in FAILURE_FOLDERS[2:] else 'executed-script.py'
            required += (runner, 'failure-explanation.json')
        for name in required:
            require((directory / name).is_file(), 'Incomplete evidence directory: ' + folder + '/' + name)
        evidence.extend(p for p in directory.rglob('*') if p.is_file())
    return evidence


def verify(result):
    apk = ROOT / 'dist' / result['artifact']
    require(apk.is_file() and sha(apk) == result['artifact_sha256'], 'Release APK changed')
    require(apk.stat().st_size == result['bytes'], 'Release APK size changed')
    for key, prefix in [('source_sha256', ROOT), ('document_sha256', PUB), ('evidence_sha256', ROOT)]:
        for name, expected in result[key].items():
            require((prefix / name).is_file() and sha(prefix / name) == expected, 'Bound file changed: ' + name)
    return result


def finalize():
    import axml
    require((axml.NEW_LABEL, axml.NEW_PACKAGE, axml.NEW_VERSION_NAME, axml.NEW_VERSION_CODE) ==
            ('星露云盒', 'com.sync.cinderbox', VERSION, CODE), 'Wrong release identity')
    build = read('evidence/cloud-build.json')
    apk = ROOT / 'dist/StardewCloudBox-1.0.0.apk'
    digest = sha(apk)
    require(build['artifact_sha256'] == digest and build['bytes'] == apk.stat().st_size, 'Build/APK mismatch')
    require(build['stage'] == 'single-apk-stable-release' and build['certificate_sha256'] == CERT, 'Wrong release stage/certificate')
    require(build['build_invocation'] == {'script':'build-cloud.ps1','skip_network':False,'skip_bridge':False}, 'Full build required')
    require(build['resources_verification']['verified'] and build['signature_verified'] and build['zip_alignment_verified'], 'Build verification incomplete')
    for section in ('production_compile', 'network_compile'):
        for name, expected in build[section]['source_sha256'].items():
            require(sha(ROOT / name) == expected, 'Compiled source changed: ' + name)
    require(build['network_compile']['rebuilt_from_source'], 'Network sources not rebuilt')
    review = read('evidence/stable-1.0.0-independent/result.json')
    device = read('evidence/stable-1.0.0-device/result.json')
    tests = read('evidence/stable-1.0.0-tests.json')
    for name, report in [('independent',review), ('device',device)]:
        require(report.get('passed', report.get('ok', False)) and report['apk_sha256'] == digest, name + ' review incomplete or stale')
    require(tests['passed'] and tests['exit_code'] == 0 and tests['tests_run'] >= 50, 'Current test suite incomplete')
    require(tests.get('apk_sha256') == digest, 'Current test suite was bound to another APK')
    verify_evidence_bindings(review, device, tests)
    visual = read('evidence/stable-1.0.0-independent/visual-review.json')
    require(visual.get('passed_observed_screens') and not visual.get('open_findings')
            and visual.get('apk_sha256') == digest, 'Current visual review incomplete or stale')
    for name, expected in visual.get('evidence', {}).items():
        require('/' not in name and chr(92) not in name, 'Invalid screenshot name')
        require_bound_file('evidence/stable-1.0.0-device/' + name, expected, 'visually reviewed screenshot')
    migration = read('evidence/stable-1.0.0-bridge-migration/result.json')
    require(migration.get('passed') and migration.get('apk_sha256') == digest,
            'Installed bridge branding migration not verified')
    require(review['frozen_cloud8_files_verified'] == 996 and review['unchanged_managed_assemblies'] == 255, 'Preservation review incomplete')
    for folder in SUPERSEDED_FOLDERS:
        superseded = read('evidence/' + folder + '/ARCHIVE.json')
        for name, expected in superseded['files'].items():
            require_bound_file('evidence/' + folder + '/' + name,
                               expected, 'superseded unpublished candidate')
    evidence = collect_evidence()
    subprocess.run([sys.executable, str(PUB/'scripts/sync_integration_sources.py'), '--source', str(ROOT), '--check'], check=True)
    sys.path.insert(0, str(PUB / 'scripts'))
    from sync_integration_sources import selected
    sources = selected(ROOT)
    docs = [PUB/p for p in ('README.md','LICENSE','THIRD-PARTY-NOTICES.txt','integration/ATTRIBUTION.md',
            'integration/SOURCE-MANIFEST.json','integration/Cinderbox-Cloud/README.md',
            'integration/Cinderbox-Cloud/BUILDING.md','integration/Cinderbox-Cloud/VALIDATION.md')]
    result = {'schema_version':7,'application_name':'星露云盒','version_name':VERSION,'version_code':CODE,
        'package':'com.sync.cinderbox','artifact':apk.name,'artifact_sha256':digest,'bytes':apk.stat().st_size,
        'certificate_sha256':CERT,'baseline_release':'v0.8.1-cloud.8','baseline_archive_files_verified':996,
        'scope':'Branding, home Discord removal, attribution, safe existing-bridge-manifest branding migration and release/update migration; cloud synchronization and authentication logic unchanged.',
        'verification':{'full_build':True,'signature_verified':True,'zip_alignment_verified':True,
            'python_tests':tests['tests_run'],'independent_static_review':True,'emulator_upgrade_ui':True,
            'physical_device_verified':False,'real_steam_roundtrip_verified':False,'game_smapi_verified':False},
        'user_feedback':{'version':'0.8.1-cloud.8','login_success_reported':True,'scope':'User correction only; not blanket acceptance of all devices or flows.'},
        'source_sha256':records(sources+[ROOT/'README.md'],ROOT),'document_sha256':records(docs,PUB),
        'evidence_sha256':records(evidence,ROOT),
        'limitations':['No new real Steam authentication or cloud-write acceptance performed for 1.0.0.',
            'Game/SMAPI save events, full real-cloud roundtrip, physical ARM64 and 16KB-page devices remain unverified.',
            'Emulator upgrade confirms observed session, notification permission, theme/navigation and save-file preservation; private account databases were not inspected.']}
    verify(result)
    encoded=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    OUT.write_text(encoded,encoding='utf8')
    (ROOT/'dist/BUILD-INFO.json').write_text(encoded,encoding='utf8')
    (ROOT/'dist/SHA256SUMS.txt').write_text(digest+'  '+apk.name+'\n',encoding='ascii')
    (ROOT/'dist/STATUS.txt').write_text('星露云盒 1.0.0 正式版\n同签名覆盖升级；请勿卸载或清除数据。\n完整构建、静态检查与模拟器界面检查结果见 BUILD-INFO.json。未完成的真机、游戏和完整云端往返验收仍列为未验证。\n',encoding='utf8')
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    result=verify(read('dist/DELIVERY-METADATA.json')) if args.verify else finalize()
    print(json.dumps({k:result[k] for k in ('version_name','version_code','artifact','artifact_sha256','bytes','verification')},ensure_ascii=True,indent=2))
