"""Bind cloud.7 notification repair, its actual checks and the signed test APK.

Reads private local evidence only; never authenticates, edits saves or publishes.
The frozen cloud.6 record is a baseline, not a claim of cloud.7 device acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT.parent / 'Cinderbox-Publish'
OUT = ROOT / 'dist/DELIVERY-METADATA.json'
VERSION, CODE = '0.8.1-cloud.7', 113007
CERT = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'
BASELINE_SHA = '71170648b89808e2452a4beccdf777717dee37afabdd4072911e0c7a031df5e6'


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8-sig'))


def hashes(values, prefix=ROOT):
    for name, digest in values.items():
        path = Path(name) if Path(name).is_absolute() else prefix / name
        require(path.is_file() and sha(path) == digest, 'Changed input: ' + str(path))


def records(paths):
    return {p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p): sha(p)
            for p in sorted(set(paths))}


def offline(path):
    result = read(path)
    require(result.get('passed', result.get('ok', False)), 'Failed check: ' + path)
    require(not any(result.get(k, False) for k in
                    ('real_account_used', 'real_network', 'device_used', 'real_steam', 'android_device')),
            'Unexpected offline check scope: ' + path)
    if 'source_sha256' in result:
        hashes(result['source_sha256'])
    return result


def baseline():
    archive = ROOT / 'evidence/releases/cloud.6-published'
    old = json.loads((archive / 'ARCHIVE.json').read_text(encoding='utf8'))
    require(old['version'] == '0.8.1-cloud.6' and old['artifact_sha256'] == BASELINE_SHA,
            'Unexpected baseline release')
    require(len(old['files']) == 455, 'Unexpected cloud.6 frozen inventory')
    for item in old['files']:
        path = archive / item['path']
        require(path.stat().st_size == item['bytes'] and sha(path) == item['sha256'],
                'Published cloud.6 archive changed: ' + item['path'])
    # This repair may change the notification UI and expose the existing channel
    # constant. Authentication, transfer, save paths, bridge and host theme remain
    # byte-for-byte identical to the frozen released production sources.
    unchanged = []
    android = 'workspace/cloud-android/src/com/sync/cinderbox/cloud/'
    expected_android = set()
    for item in old['files']:
        name = item['path']
        if name.startswith(android) and name.endswith('.java'):
            expected_android.add(Path(name).name)
        selected = name.startswith(('workspace/cloud-core/src/main/',
                                    'workspace/cloud-network/src/main/', 'workspace/bridge/'))
        selected |= (name.startswith(android) and name.endswith('.java') and
                     Path(name).name not in ('CloudFragment.java', 'CloudService.java'))
        if selected:
            current = ROOT / name.removeprefix('workspace/')
            require(current.is_file() and sha(current) == item['sha256'],
                    'Unrelated production input changed: ' + name)
            unchanged.append(name.removeprefix('workspace/'))
    directory = ROOT / 'cloud-android/src/com/sync/cinderbox/cloud'
    require({p.name for p in directory.glob('*.java')} == expected_android | {'CloudNotifications.java'},
            'Unexpected Android production class additions/removals')
    old_service = (archive / android / 'CloudService.java').read_bytes()
    needle = b'private static final String CHANNEL='
    require(old_service.count(needle) == 1, 'Unexpected baseline channel declaration')
    require((directory / 'CloudService.java').read_bytes() ==
            old_service.replace(needle, b'static final String CHANNEL='),
            'CloudService changes exceed the existing channel constant visibility')
    return archive, old, unchanged


def fragment_review(folder, test, assertions, methods=None):
    result = offline('build/' + folder + '/result.json')
    fragment = ROOT / 'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java'
    require(result['fragment_sha256'] == sha(fragment) and
            result['harness_sha256'] == sha(ROOT / 'tools' / test),
            'Fragment source/harness changed: ' + folder)
    require(result['assertions'] >= assertions, 'Incomplete assertions: ' + folder)
    if methods is not None:
        require(result['method_count'] >= methods, 'Incomplete production method coverage: ' + folder)
    return result


def finalize():
    archive, old, unchanged = baseline()
    build = read('evidence/cloud-build.json')
    apk = Path(build['artifact'])
    digest = sha(apk)
    require(digest == build['artifact_sha256'] and apk.stat().st_size == build['bytes'],
            'Build/APK mismatch')
    require(build['signature_verified'] and build['zip_alignment_verified'],
            'APK signature/alignment verification incomplete')
    require(build['build_invocation'] ==
            {'script': 'build-cloud.ps1', 'skip_network': False, 'skip_bridge': False},
            'Requires a complete non-skip build')
    require(read('evidence/cloud7-full-build.txt')['artifact_sha256'] == digest,
            'Cloud.7 full build log mismatch')
    require((ROOT / 'dist/SHA256SUMS-cloud.txt').read_text().split()[0] == digest,
            'Checksum mismatch')
    badging = (ROOT / 'evidence/cloud-badging.txt').read_text(encoding='utf8')
    require(f"versionCode='{CODE}'" in badging and f"versionName='{VERSION}'" in badging,
            'Wrong delivery version')
    require(CERT in (ROOT / 'evidence/cloud-signature.txt').read_text().lower(),
            'Stable signing certificate changed')
    import axml
    with zipfile.ZipFile(apk) as package:
        document = axml.BinaryXmlDocument.parse(package.read('AndroidManifest.xml'))
    permissions = [node for node in document.root.children if node.tag == 'uses-permission' and
                   node.attribute('name') and
                   node.attribute('name').value == 'android.permission.POST_NOTIFICATIONS']
    require(len(permissions) == 1 and permissions[0].attribute('maxSdkVersion') is None,
            'Requires exactly one unrestricted root POST_NOTIFICATIONS declaration')
    compiled = build['production_compile']
    hashes(compiled['source_sha256'])
    helper = 'cloud-android/src/com/sync/cinderbox/cloud/CloudNotifications.java'
    require(compiled['passed'] and helper in compiled['source_sha256'] and
            sha(ROOT / compiled['jar']) == compiled['jar_sha256'],
            'Current production compilation/helper binding incomplete')
    network = offline('cloud-network/build/test-results.json')
    runtime = read('cloud-network/build/runtime-jars.json')
    require(network['assertions'] >= 3531 and network['network_sha256'] == runtime['network_sha256'] ==
            compiled['network_jar_sha256'] == sha(ROOT / 'cloud-network/build/network.jar'),
            'Network regression/build binding incomplete')
    for item in runtime['artifacts']:
        require(sha(item['path']) == item['sha256'], 'Dependency changed')
    core = (ROOT / 'evidence/core-tests-jvm.txt').read_text(encoding='utf8')
    for marker in ('PASS: 293 assertions;', 'PASS SaveValidator: 66 assertions;',
                   'PASS: 10 directory-swap assertions;', 'PASS SaveDetails: 89 assertions;'):
        require(marker in core, 'Core full-build check incomplete: ' + marker)
    require('RESULT: 16 tests passed; 0 platform capability skips.' in
            (ROOT / 'evidence/bridge-build-tests.txt').read_text(encoding='utf8'),
            'Bridge full-build check incomplete')
    python = (ROOT / 'evidence/python-tests-cloud7.txt').read_text(encoding='utf8')
    count = re.search(r'Ran (\d+) tests', python)
    require(count and int(count[1]) >= 43 and re.search(r'^OK\s*$', python, re.M) and
            'FAILED' not in python, 'Cloud.7 Python checks incomplete')
    notifications = offline('build/notifications-validation/result.json')
    for name in ('helper_jvm', 'fragment_jvm', 'android35_compile'):
        require(notifications[name]['passed'], 'Notification check failed: ' + name)
    require(notifications['helper_jvm']['assertions'] >= 61 and
            notifications['fragment_jvm']['assertions'] >= 36 and
            {'renderMore', 'updateNotificationViews', 'openLoginNotifications',
             'onResume', 'onRequestPermissionsResult'}.issubset(
                 notifications['fragment_jvm']['methods']),
            'Notification helper or exact Fragment coverage incomplete')
    notification_compile = notifications['android35_compile']
    hashes(notification_compile['source_sha256'])
    hashes(notification_compile['compile_classpath_sha256'])
    require(notification_compile['compiled_class_count'] >= 62 and
            notification_compile['android_jar_sha256'] ==
            sha(ROOT.parent / '.tools/android-sdk/platforms/android-35/android.jar'),
            'Notification full Android compilation binding incomplete')
    require(helper in notifications['source_sha256'] and
            'tools/test_cloud_notifications.py' in notifications['source_sha256'],
            'Notification source/harness bindings absent')
    login = fragment_review('fragment-login-validation', 'test_cloud_fragment_login_methods.py', 93, 21)
    viewer = fragment_review('fragment-save-viewer-validation', 'test_cloud_fragment_save_viewer.py', 69, 38)
    theme = offline('build/fragment-text-button-validation/source-binding.json')
    fragment = ROOT / 'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java'
    require(theme['assertions'] >= 501 and theme['fragment_sha256'] == sha(fragment) and
            theme['harness_sha256'] == sha(ROOT / 'tools/test_cloud_fragment_text_buttons.py') and
            theme['theme_sha256'] == sha(ROOT / 'cloud-android/src/com/sync/cinderbox/cloud/CloudTheme.java'),
            'Current theme checks/source binding incomplete')
    background = offline('build/review-harnesses/background-auth/result.json')
    require(background['runner_sha256'] ==
            sha(ROOT / 'tools/review-harnesses/run_background_auth_review.py'),
            'Foreground review runner changed')
    for name in ('service', 'runtime'):
        suite = background[name]
        require(suite['ok'] and suite['compile_exit'] == suite['exit_code'] == 0,
                'Current foreground suite failed: ' + name)
        hashes(suite['production_sha256'])
    require(background['service']['android35_compile_exit'] == 0,
            'Current foreground real Android compilation failed')
    audit = read('evidence/apk-final-independent-review.json')
    require(audit['ok'] and not audit['errors'] and len(audit['checks']) == 10 and
            audit['checks'][0]['details']['sha256'] == digest, 'Final APK audit binding incomplete')
    for name, value in audit['review_source_sha256'].items():
        require(sha(ROOT / 'evidence' / name) == value, 'APK reviewer changed')
    device = read('evidence/cloud7-notification-device/result.json')
    require(device['ok'] and device['apk_sha256'] == digest and
            device['script_sha256'] == sha(ROOT / 'evidence/cloud7-notification-device.py'),
            'Notification device runner/APK binding incomplete')
    for name in ('requested_permission_present', 'permission_dialog_observed',
                 'permission_granted_after_allow', 'settings_opened', 'return_status_refreshed',
                 'authenticated_session_preserved', 'save_bytes_sizes_mtimes_preserved',
                 'login_notification_entry_visible',
                 'login_notification_prompt_hidden_after_allow',
                 'login_chooser_no_automatic_authentication_or_prompt'):
        require(device[name] is True, 'Notification device observation incomplete: ' + name)
    for name in ('session_logout_or_clear', 'real_steam_login',
                 'explicit_cloud_write_initiated', 'game_entered'):
        require(device[name] is False, 'Unexpected notification device scope: ' + name)
    before = ROOT / 'evidence/cloud7-notification-device/save-files-before.txt'
    after = ROOT / 'evidence/cloud7-notification-device/save-files-after.txt'
    require(before.read_bytes() == after.read_bytes(), 'Save inventory changed during notification QA')
    channel = read('evidence/cloud7-notification-channel-device/result.json')
    require(channel['ok'] and channel['apk_sha256'] == digest and
            channel['script_sha256'] == sha(ROOT / 'evidence/cloud7-channel-device.py'),
            'Original notification channel device/APK binding incomplete')
    for name in ('original_channel_enabled_before', 'original_channel_switch_can_disable',
                 'return_refresh_detects_closed_channel', 'production_button_opens_original_channel',
                 'channel_final_enabled', 'return_refresh_detects_enabled_channel',
                 'authenticated_session_preserved'):
        require(channel[name] is True, 'Original channel device observation incomplete: ' + name)
    require(channel['real_steam_login'] is False and
            channel['cloud_or_save_write_action_clicked'] is False,
            'Unexpected original channel device scope')
    excludes = {'build', 'bin', 'obj', 'artifacts', '__pycache__', '.tooling', '.gradle'}
    extensions = {'.java', '.kt', '.py', '.ps1', '.cs', '.csproj', '.json', '.md', '.txt', '.Companion'}
    sources = [p for folder in ('cloud-core', 'cloud-network', 'cloud-android', 'bridge', 'tools')
               for p in (ROOT / folder).rglob('*') if p.is_file() and p.suffix in extensions and
               not set(p.relative_to(ROOT).parts) & excludes]
    sources.extend(ROOT / n for n in ('build-cloud.ps1', 'build-host.ps1'))
    docs = [ROOT / 'README.md', *(PUB / n for n in
            ('README.md', 'integration/ATTRIBUTION.md', 'integration/Cinderbox-Cloud/README.md',
             'integration/Cinderbox-Cloud/BUILDING.md', 'integration/Cinderbox-Cloud/VALIDATION.md'))]
    evidence = [ROOT / 'evidence' / n for n in
                ('cloud-build.json', 'cloud-signature.txt', 'cloud-badging.txt', 'cloud-manifest.txt',
                 'cloud-d8.txt', 'cloud7-full-build.txt', 'cloud7-full-build-stderr.txt',
                 'python-tests-cloud7.txt', 'core-tests-jvm.txt', 'network-build-tests.txt',
                 'bridge-build-tests.txt', 'apk-final-independent-review.json',
                 'apk-final-independent-signature.txt', 'apk-final-independent-hooks.txt',
                 'review_final_apk.py', 'FinalHookSelection.java', 'cloud7-notification-device.py',
                 'cloud7-channel-device.py')]
    for folder in ('build/notifications-validation', 'build/fragment-login-validation',
                   'build/fragment-text-button-validation', 'build/fragment-save-viewer-validation',
                   'build/review-harnesses/background-auth', 'evidence/cloud7-notification-device',
                   'evidence/cloud7-notification-channel-device'):
        evidence.extend(p for p in (ROOT / folder).rglob('*') if p.is_file() and
                        p.suffix not in ('.class', '.jar', '.pyc'))
    evidence.extend([ROOT / 'cloud-network/build/network.jar',
                     ROOT / 'cloud-network/build/runtime-jars.json',
                     ROOT / 'cloud-network/build/test-results.json', ROOT / compiled['jar'],
                     archive / 'ARCHIVE.json'])
    for name in ('release-notes-cloud7.md', 'cloud7-user-feedback.json'):
        path = ROOT / 'evidence' / name
        if path.is_file():
            evidence.append(path)
    result = {
        'schema_version': 5, 'version_name': VERSION, 'version_code': CODE,
        'artifact': str(apk), 'artifact_sha256': digest, 'bytes': apk.stat().st_size,
        'certificate_sha256': CERT, 'baseline_release': 'v0.8.1-cloud.6',
        'baseline_archive_files_verified': len(old['files']),
        'unchanged_production_source_files_verified': unchanged,
        'scope': 'Cloud.7 notification permission declaration, explicit request/settings UI, current-source offline regressions, full build and preserved-session MuMu notification authorization/settings checks only',
        'verification': {
            'python_tests': int(count[1]), 'network_assertions': network['assertions'],
            'core_assertions': 458, 'bridge_tests': 16,
            'notification_helper_jvm_assertions': notifications['helper_jvm']['assertions'],
            'notification_fragment_jvm_assertions': notifications['fragment_jvm']['assertions'],
            'notification_android35_compilation_verified': True,
            'login_ui_assertions': login['assertions'], 'viewer_ui_assertions': viewer['assertions'],
            'theme_ui_assertions': theme['assertions'],
            'background_service_cases': background['service']['cases'],
            'background_service_assertions': background['service']['assertions'],
            'runtime_auth_cases': background['runtime']['cases'],
            'runtime_auth_assertions': background['runtime']['assertions'],
            'apk_static_checks': 10, 'notification_emulator_authorization_verified': True,
            'original_notification_channel_device_switch_verified': True,
            'real_phone_authentication_verified': False, 'real_phone_notification_verified': False},
        'source_sha256': records(sources), 'document_sha256': records(docs),
        'evidence_sha256': records(evidence),
        'limitations': [
            'Xiaomi/MIUI/HyperOS notification switches and actual background Steam approval require user phone acceptance',
            'Permission grant and an existing notification channel do not guarantee OEM background retention or a real successful login',
            'Channel settings return screenshot captured a transient nonfatal CancellationException toast; its source was not established or repaired in this notification-only change',
            'No new real Steam login/upload/download/conflict/restore round trip; existing emulator session is preserved',
            'Cloud.6 UI and preparation-only evidence remains frozen historical baseline, not new cloud.7 phone acceptance',
            'No phone gameplay/SMAPI save-event/Saves isolation/physical ARM64/16KB acceptance claim',
            'MuMu __errno_location game-start blocker remains unresolved; no emulator gameplay claim']}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if args.verify:
        baseline()
    result = read('dist/DELIVERY-METADATA.json') if args.verify else finalize()
    require(result['version_name'] == VERSION and sha(result['artifact']) == result['artifact_sha256'],
            'Delivered artifact changed')
    for key in ('source_sha256', 'document_sha256', 'evidence_sha256'):
        hashes(result[key])
    print(json.dumps({'ok': True, 'version_name': VERSION,
                      'artifact_sha256': result['artifact_sha256'],
                      'checked_files': sum(len(result[k]) for k in
                                           ('source_sha256', 'document_sha256', 'evidence_sha256')),
                      'real_phone_authentication_verified': False,
                      'real_phone_notification_verified': False}, indent=2))


if __name__ == '__main__':
    main()
