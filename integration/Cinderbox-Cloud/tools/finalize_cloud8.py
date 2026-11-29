"""Bind cloud.8 bounded login recovery, its actual checks and the signed test APK.

Reads private local evidence only; never authenticates, edits saves or publishes.
Frozen releases and emulator checks are not Redmi K70 / HyperOS 3 login acceptance.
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
VERSION, CODE = '0.8.1-cloud.8', 113008
CERT = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'
BASELINE_SHA = 'c33e7fcaff803f735864ef4277b56489c0ae9e1ef15f2bfaf92d960e6c253128'
AUTH_REPORT = 'build/review-harnesses/auth-recovery/cloud8-final-guard/result.json'
FACADE_REPORT = 'build/review-harnesses/login-reentry/cloud8-final/result.json'
MOBILE_REPORT = 'build/review-harnesses/mobile-approval/cloud8-final-guard/result.json'
INDEPENDENT_AUTH_REVIEW = 'evidence/cloud8-independent-auth-review/REVIEW.md'
DEVICE_REPORT = 'evidence/cloud8-device/result.json'
APK_REVIEW = 'evidence/cloud8-apk-independent-review.json'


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
    require(not any(result.get(k, False) for k in
                    ('real_steam_login', 'network_or_account_used', 'manual_authentication_executed')),
            'Unexpected authentication/device use in offline check: ' + path)
    return result


def baseline():
    pinned = {
        'cloud.7-published': (462, BASELINE_SHA, 'e88c08b20a0ee9088828fa42d63cd0f21725cb82301d11bc8eb98f29fc6f121e'),
        'cloud.6-published': (455, '71170648b89808e2452a4beccdf777717dee37afabdd4072911e0c7a031df5e6', '98de90015a4e89f6480e05d459145f27396410c7e95fefe77584ce494b91a578'),
        'cloud.5-published': (326, '5e3eddfdd81b9f1c0de89e757e2f087f24fa88b6666a9a6d97a577e64fda2539', '1814fd0daddb781ce48e56d3a7ace00fcd191c1f780306e1628539057f2f7195')}
    inventories = {}
    for name, (count, artifact, index_sha) in pinned.items():
        folder = ROOT / 'evidence/releases' / name
        require(sha(folder / 'ARCHIVE.json') == index_sha, 'Frozen archive index changed: ' + name)
        inventory = json.loads((folder / 'ARCHIVE.json').read_text(encoding='utf8'))
        require(len(inventory['files']) == count and inventory['artifact_sha256'] == artifact,
                'Unexpected frozen release inventory: ' + name)
        for item in inventory['files']:
            path = folder / item['path']
            require(path.is_file() and path.stat().st_size == item['bytes'] and sha(path) == item['sha256'],
                    'Frozen release changed: ' + name + '/' + item['path'])
        inventories[name] = inventory
    archive = ROOT / 'evidence/releases/cloud.7-published'
    old = inventories['cloud.7-published']
    mutable = {
        'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java',
        'cloud-android/src/com/sync/cinderbox/cloud/CloudService.java',
        'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java',
        'cloud-network/src/main/kotlin/com/sync/cinderbox/cloud/network/NetworkFacade.kt',
        'cloud-network/src/main/kotlin/com/sync/cinderbox/cloud/network/steam/SteamAuthenticator.kt'}
    added = {'cloud-android/src/com/sync/cinderbox/cloud/CloudBackgroundLogin.java',
             'cloud-android/src/com/sync/cinderbox/cloud/CloudLoginDiagnostics.java'}
    unchanged, original = [], set()
    for item in old['files']:
        name = item['path'].removeprefix('workspace/')
        production = name.startswith(('cloud-core/src/main/', 'cloud-network/src/main/',
                                      'cloud-android/src/', 'bridge/'))
        if not item['path'].startswith('workspace/') or not production:
            continue
        original.add(name)
        if name not in mutable:
            require((ROOT/name).is_file() and sha(ROOT/name) == item['sha256'],
                    'Unrelated production input changed: ' + name)
            unchanged.append(name)
    current = {p.relative_to(ROOT).as_posix() for base in ('cloud-core/src/main',
               'cloud-network/src/main', 'cloud-android/src', 'bridge')
               for p in (ROOT/base).rglob('*') if p.is_file() and
               not set(p.relative_to(ROOT).parts) & {'build', 'bin', 'obj', 'artifacts'}}
    require(current == original | added, 'Unexpected production class or bridge input additions/removals')
    return archive, old, unchanged


def source_report(path, runner=None):
    result = offline(path)
    if runner is not None:
        require(result.get('runner_sha256') == sha(ROOT/runner), 'Review runner changed: ' + path)
    for key in ('source', 'actual_sources', 'fixtures', 'frozen_sources', 'input_evidence'):
        for item in result.get(key, []):
            input_path = Path(item['path'])
            if not input_path.is_absolute():
                input_path = ROOT/input_path
            require(sha(input_path) == item['sha256'], 'Review input changed: ' + item['path'])
    for key in ('compiler_exit_code', 'run_exit_code', 'compile_exit', 'exit_code'):
        if key in result:
            require(result[key] == 0, 'Review command failed: ' + path + '/' + key)
    if 'production' in result:
        hashes(result['production'], ROOT/'cloud-android/src/com/sync/cinderbox/cloud')
    return result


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
    require(read('evidence/cloud8-full-build.txt')['artifact_sha256'] == digest,
            'Cloud.8 full build log mismatch')
    require((ROOT / 'dist/SHA256SUMS-cloud.txt').read_text().split()[0] == digest,
            'Checksum mismatch')
    badging = (ROOT / 'evidence/cloud-badging.txt').read_text(encoding='utf8')
    require("package: name='com.sync.cinderbox'" in badging and
            f"versionCode='{CODE}'" in badging and f"versionName='{VERSION}'" in badging,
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
    network_binding = source_report('evidence/cloud8-network-build-binding.json')
    require(len(network_binding.get('checks', {})) == 11 and
            all(value is True for value in network_binding['checks'].values()) and
            all(value == network['network_sha256'] for value in
                network_binding['network_jar_hash_bindings'].values()) and
            network_binding['apk']['sha256'] == digest and
            network_binding['apk']['bytes'] == apk.stat().st_size and
            len(network_binding.get('bytecode_checks', [])) == 4 and
            all(item.get('passed') for item in network_binding['bytecode_checks']),
            'Post-build network source/jar/dependency observation incomplete')
    core = (ROOT / 'evidence/core-tests-jvm.txt').read_text(encoding='utf8')
    for marker in ('PASS: 293 assertions;', 'PASS SaveValidator: 66 assertions;',
                   'PASS: 10 directory-swap assertions;', 'PASS SaveDetails: 89 assertions;'):
        require(marker in core, 'Core full-build check incomplete: ' + marker)
    require('RESULT: 16 tests passed; 0 platform capability skips.' in
            (ROOT / 'evidence/bridge-build-tests.txt').read_text(encoding='utf8'),
            'Bridge full-build check incomplete')
    python = (ROOT / 'evidence/python-tests-cloud8.txt').read_text(encoding='utf8')
    count = re.search(r'Ran (\d+) tests', python)
    require(count and int(count[1]) >= 46 and re.search(r'^OK\s*$', python, re.M) and
            'FAILED' not in python, 'Cloud.8 Python checks incomplete')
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
        hashes(suite['fixture_sha256'], ROOT/'build/review-harnesses/background-auth'/name)
    require(background['service']['android35_compile_exit'] == 0,
            'Current foreground real Android compilation failed')
    background_binding = source_report('evidence/cloud8-background-auth-rerun-binding.json',
                                      'tools/review-harnesses/run_background_auth_review.py')
    require(background_binding['result_sha256'] ==
            sha(ROOT/'build/review-harnesses/background-auth/result.json') and
            all(value is True for value in background_binding['checks'].values()) and
            background_binding['old_result_sha256'] ==
            sha(ROOT/background_binding['old_snapshot']/'result.json'),
            'Current foreground rerun and historical report binding incomplete')
    auth = source_report(AUTH_REPORT, 'tools/review-harnesses/run_auth_recovery_review.py')
    require(auth.get('actual_full_authenticator') and auth.get('actual_coordinator') and
            auth.get('assertions', 0) > 0 and auth.get('cases') and
            all(item.get('ok') for item in auth['cases']), 'Current actual auth recovery coverage incomplete')
    facade = source_report(FACADE_REPORT,
                           'tools/review-harnesses/run_login_reentry_review.py')
    require(facade.get('actual_facade_source') and facade.get('explicit_mode_cases') and
            facade.get('background_cancel_cases') and facade.get('assertions', 0) > 0 and
            all(item.get('ok') for item in facade['cases']), 'Current actual facade coverage incomplete')
    require({'publish_pending_approve_reuses_exact_challenge_without_authentication',
             'publish_pending_device_guard_reuses_exact_challenge_without_authentication',
             'publish_pending_email_guard_reuses_exact_challenge_without_authentication',
             'publish_pending_qr_reuses_exact_challenge_without_authentication'}.issubset(
                 {item['name'] for item in facade['cases']}), 'Passive challenge replay cases absent')
    mobile = source_report(MOBILE_REPORT, 'tools/review-harnesses/run_mobile_approval_review.py')
    require(mobile.get('actual_full_authenticator_source') and
            mobile.get('actual_coordinator_source') and mobile.get('background_cancel_cases') and
            mobile.get('assertions', 0) >= 290 and len(mobile.get('cases', [])) >= 43 and
            all(item.get('ok') for item in mobile['cases']) and
            mobile.get('shared_helper_sha256') ==
            sha(ROOT/'tools/review-harnesses/run_login_reentry_review.py'),
            'Current actual mobile approval regression coverage incomplete')
    require(sha(ROOT/INDEPENDENT_AUTH_REVIEW) ==
            '9007405216df811c214182c5f1ea03c8c102bbe9d60a736a4575fe9264a354c8',
            'Final independent authentication review changed')
    independent_auth = source_report(
        'evidence/cloud8-independent-auth-review/full-recovery-final/result.json',
        'tools/review-harnesses/run_auth_recovery_review.py')
    require(independent_auth.get('actual_full_authenticator') and
            independent_auth.get('actual_coordinator') and
            independent_auth.get('assertions', 0) >= 361 and
            len(independent_auth.get('cases', [])) >= 59 and
            all(item.get('ok') for item in independent_auth['cases']),
            'Final independent full authentication coverage incomplete')
    cross_attempt = source_report(
        'evidence/cloud8-independent-auth-review/cloud8-final-cross-attempt/result.json')
    require(cross_attempt.get('actual_sources') and
            cross_attempt.get('assertions', 0) >= 7 and
            len(cross_attempt.get('cases', [])) >= 3 and
            all(item.get('ok') for item in cross_attempt['cases']),
            'Final independent cross-attempt coverage incomplete')
    diagnostics = source_report('evidence/cloud8-login-diagnostics/implementation.json')
    for key in ('helper_cases', 'service_diagnostics', 'service_existing_regression'):
        require(diagnostics[key]['ok'] and diagnostics[key]['assertions'] > 0,
                'Diagnostics suite incomplete: ' + key)
    require(diagnostics['android35_helper_and_service_compile']['passed'],
            'Current diagnostics/service Android 35 compilation incomplete')
    require(diagnostics['android35_helper_and_service_compile']['android_jar_sha256'] ==
            sha(ROOT.parent/'.tools/android-sdk/platforms/android-35/android.jar'),
            'Diagnostics Android compile API changed')
    require(diagnostics['network_or_account_used'] is False and diagnostics['device_used'] is False,
            'Unexpected diagnostics regression scope')
    for name in ('runtime', 'ipc', 'queue', 'schedule', 'save-details'):
        source_report('evidence/cloud8-login-diagnostics/' + name + '.json')
    replay = source_report('build/background-login-ui-validation/result.json')
    require(replay['assertions'] >= 35 and
            {'showBackgroundLoginHelp', 'copyLoginDiagnostics', 'restoreLoginDisplay'}.issubset(
                replay['actual_fragment_methods']), 'Current help/return UI coverage incomplete')
    audit = read(APK_REVIEW)
    require(audit['ok'] and not audit['errors'] and len(audit['checks']) == 10 and
            audit['checks'][0]['details']['sha256'] == digest, 'Final APK audit binding incomplete')
    for name, value in audit['review_source_sha256'].items():
        require(sha(ROOT / 'evidence' / name) == value, 'APK reviewer changed')
    visual = read('evidence/cloud8-ui-visual-review.json')
    require(visual['ok'] and visual['artifact_sha256'] == digest and
            not visual['blocking_visual_findings'], 'Current captured UI visual review incomplete')
    for item in visual['inputs']:
        require(item['visually_inspected'] and sha(ROOT/item['png']) == item['png_sha256'] and
                sha(ROOT/item['xml']) == item['xml_sha256'],
                'Visual review input changed: ' + item['name'])
    lifecycle_path = ROOT/'evidence/cloud8-notification-lifecycle-review.json'
    lifecycle = read('evidence/cloud8-notification-lifecycle-review.json')
    require(sha(lifecycle_path) ==
            '79945da0781d3a5739d5c168c766b0fa23c53096a53de0287fcc616f8b07a9df' and
            len(lifecycle['findings']) == 7 and
            lifecycle['conclusion']['on_foreground_or_subscription_directly_stops_notification'] is False and
            lifecycle['conclusion']['notification_removal_proven_to_cause_reported_disconnect'] is False and
            lifecycle['conclusion']['cloud7_and_current_keepalive_byte_identical'] is True,
            'Final notification lifecycle review changed or expanded its scope')
    lifecycle_versions = 0
    for versions in lifecycle['sources'].values():
        for item in versions.values():
            require(sha(ROOT/item['path']) == item['sha256'],
                    'Lifecycle review source changed: ' + item['path'])
            lifecycle_versions += 1
    require(lifecycle_versions == 14, 'Lifecycle current/archive source coverage incomplete')
    device = read(DEVICE_REPORT)
    require(device['ok'] and device['apk_sha256'] == digest,
            'Cloud.8 emulator observation/APK binding incomplete')
    require(device.get('script_path') and device['script_sha256'] == sha(ROOT/device['script_path']),
            'Current device review script binding incomplete')
    for name in ('authenticated_session_preserved', 'save_bytes_sizes_mtimes_preserved',
                 'four_tab_navigation_preserved', 'no_process_fatal'):
        require(device[name] is True, 'Cloud.8 device observation incomplete: ' + name)
    for name in ('session_logout_or_clear', 'real_steam_login',
                 'explicit_cloud_write_initiated', 'game_entered', 'target_data_cleared'):
        require(device[name] is False, 'Unexpected cloud.8 device scope: ' + name)
    before = ROOT / Path(DEVICE_REPORT).parent / 'save-files-before.txt'
    after = ROOT / Path(DEVICE_REPORT).parent / 'save-files-after.txt'
    require(before.is_file() and after.is_file() and before.read_bytes() == after.read_bytes(),
            'Device save contents, sizes or mtimes changed')
    for name, value in device.get('evidence_sha256', {}).items():
        require(sha(ROOT/Path(DEVICE_REPORT).parent/name) == value,
                'Device evidence changed: ' + name)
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
                 'cloud-d8.txt', 'cloud8-full-build.txt', 'cloud8-full-build-stderr.txt',
                 'python-tests-cloud8.txt', 'core-tests-jvm.txt', 'network-build-tests.txt',
                 'bridge-build-tests.txt', 'apk-final-independent-review.json',
                 'apk-final-independent-signature.txt', 'apk-final-independent-hooks.txt',
                 'review_final_apk.py', 'FinalHookSelection.java')]
    for folder in ('build/notifications-validation', 'build/fragment-login-validation',
                   'build/fragment-text-button-validation', 'build/fragment-save-viewer-validation',
                   'build/review-harnesses/background-auth', 'evidence/cloud8-device', 'evidence/cloud8-login-diagnostics',
                   'evidence/cloud8-device-initial-scroll-assumption',
                   'evidence/cloud8-device-second-scroll-assumption',
                   'evidence/cloud8-device-third-navigation-assumption',
                   'evidence/cloud8-background-auth-prerun-cloud7-report',
                   'evidence/cloud8-ui-visual-inputs',
                   'build/background-login-ui-validation', str(Path(AUTH_REPORT).parent),
                   str(Path(FACADE_REPORT).parent), str(Path(MOBILE_REPORT).parent),
                   'evidence/cloud8-independent-auth-review'):
        evidence.extend(p for p in (ROOT / folder).rglob('*') if p.is_file() and
                        p.suffix not in ('.class', '.jar', '.pyc'))
    evidence.extend([ROOT / AUTH_REPORT, ROOT / FACADE_REPORT, ROOT / MOBILE_REPORT,
                     ROOT / APK_REVIEW, ROOT / DEVICE_REPORT,
                     ROOT / device['script_path'],
                     ROOT / 'cloud-network/build/network.jar',
                     ROOT / 'cloud-network/build/runtime-jars.json',
                     ROOT / 'cloud-network/build/test-results.json', ROOT / compiled['jar'],
                     archive / 'ARCHIVE.json'])
    before_auth = ROOT/'build/review-harnesses/auth-recovery/cloud7-baseline/result.json'
    if before_auth.is_file():
        evidence.append(before_auth)
    for name in ('release-notes-cloud8.md', 'cloud8-user-feedback.json',
                 'cloud8-host-lifecycle-review.json', 'cloud8-network-build-binding.json'):
        path = ROOT / 'evidence' / name
        if path.is_file():
            evidence.append(path)
    evidence.append(ROOT/'evidence/cloud8-ui-visual-review.json')
    evidence.extend([ROOT/'evidence/cloud8-background-auth-rerun-binding.json', lifecycle_path])
    result = {
        'schema_version': 6, 'version_name': VERSION, 'version_code': CODE,
        'artifact': str(apk), 'artifact_sha256': digest, 'bytes': apk.stat().st_size,
        'certificate_sha256': CERT, 'baseline_release': 'v0.8.1-cloud.7',
        'baseline_archive_files_verified': len(old['files']),
        'unchanged_production_source_files_verified': unchanged,
        'scope': 'Cloud.8 bounded same-session login recovery, in-memory challenge replay, whitelisted diagnostics and explicit background help; current-source offline checks, full signed build and preserved-session emulator observations only',
        'verification': {
            'python_tests': int(count[1]), 'network_assertions': network['assertions'],
            'network_postbuild_observation_checks': len(network_binding['checks']),
            'network_compiler_input_source_hash_manifest_recorded': False,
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
            'apk_static_checks': 10, 'notification_emulator_authorization_verified': False,
            'original_notification_channel_device_switch_verified': False,
            'auth_recovery_assertions': auth['assertions'],
            'auth_recovery_cases': len(auth['cases']),
            'facade_cases': len(facade['cases']), 'facade_assertions': facade['assertions'],
            'mobile_approval_cases': len(mobile['cases']),
            'mobile_approval_assertions': mobile['assertions'],
            'independent_auth_recovery_cases': len(independent_auth['cases']),
            'independent_auth_recovery_assertions': independent_auth['assertions'],
            'independent_cross_attempt_cases': len(cross_attempt['cases']),
            'independent_cross_attempt_assertions': cross_attempt['assertions'],
            'diagnostics_helper_assertions': diagnostics['helper_cases']['assertions'],
            'diagnostics_service_assertions': diagnostics['service_diagnostics']['assertions'],
            'background_help_ui_assertions': replay['assertions'],
            'independent_visual_capture_pairs': len(visual['inputs']),
            'notification_lifecycle_source_versions_reviewed': lifecycle_versions,
            'notification_removal_proven_to_cause_reported_disconnect': False,
            'redmi_k70_hyperos3_background_login_verified': False,
            'real_phone_authentication_verified': False, 'real_phone_notification_verified': False},
        'source_sha256': records(sources), 'document_sha256': records(docs),
        'evidence_sha256': records(evidence),
        'limitations': [
            'Redmi K70 / HyperOS 3 user reports cloud.7 still disconnects in the background; device root cause was not established',
            'Cloud.8 requires user phone acceptance; no real new QR/password/Guard login or Xiaomi background approval is claimed',
            'Bounded AuthSession recovery cannot survive force-stop/process death or guarantee OEM background retention',
            'Only 32 allowlisted nonsecret events are retained; asynchronous preferences writes do not guarantee the final tail after abrupt termination',
            'The network build manifest does not record Kotlin compiler-input source hashes; the separate 11-check report is a post-build frozen-source, bytecode and dependency observation',
            'No real Steam upload/download/conflict/restore round trip, phone gameplay or SMAPI save-event/Saves isolation acceptance',
            'No physical ARM64/16KB acceptance; historical MuMu __errno_location game-start blocker remains unresolved',
            'Cloud.7 frozen checks are historical baseline, never a substitute for current build or test reports']}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return result


def main():
    global AUTH_REPORT, DEVICE_REPORT, APK_REVIEW
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--auth-report', default=AUTH_REPORT)
    parser.add_argument('--device-report', default=DEVICE_REPORT)
    parser.add_argument('--apk-review', default=APK_REVIEW)
    args = parser.parse_args()
    AUTH_REPORT, DEVICE_REPORT, APK_REVIEW = args.auth_report, args.device_report, args.apk_review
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
