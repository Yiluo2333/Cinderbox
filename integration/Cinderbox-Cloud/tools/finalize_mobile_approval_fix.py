"""Bind cloud.5 login modes, regression results, and the signed APK.

Needs this workspace's actual build/review/device artifacts. Never fabricates
missing evidence, authenticates, publishes, or claims a real phone login.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'dist/DELIVERY-METADATA.json'
ARCHIVE = ROOT / 'evidence/releases/cloud.4-published'
VERSION = '0.8.1-cloud.5'
CODE = 113005
CERT = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8-sig'))


def require(value, message):
    if not value:
        raise ValueError(message)


def hashes(values):
    for name, digest in values.items():
        path = Path(name) if Path(name).is_absolute() else ROOT / name
        require(path.is_file() and sha(path) == digest, 'Changed input: ' + name)


def record(paths):
    return {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p): sha(p)
            for p in sorted(set(paths))}


def review_pair(folder, old_label, source_key, runner_name, current_label='current'):
    current = read('build/review-harnesses/' + folder + '/' + current_label + '/result.json')
    old = read('build/review-harnesses/' + folder + '/' + old_label + '/result.json')
    require(current['ok'] and current['compile_exit_code'] == current['run_exit_code'] == 0, folder + ' failed')
    require(all(c['ok'] for c in current['cases']), folder + ' has failed cases')
    require(old['compile_exit_code'] == 0 and old['run_exit_code'] == 1 and not old['ok'], folder + ' baseline did not fail')
    runner = ROOT / 'tools/review-harnesses' / runner_name
    require(current['runner_sha256'] == old['runner_sha256'] == sha(runner), folder + ' runner mismatch')
    fixtures = lambda result: {Path(i['path']).name: i['sha256'] for i in result['fixtures']}
    require(fixtures(current) == fixtures(old), folder + ' before/after fixtures differ')
    for result in (current, old):
        require(result[source_key] and result['real_coroutines'] == '1.10.2', folder + ' actual-source scope changed')
        require(not any(result[k] for k in ('real_steam', 'real_network', 'android_device')), folder + ' scope changed')
        for item in result['source'] + result['fixtures'] + result['compiler']:
            require(sha(item['path']) == item['sha256'], folder + ' input changed: ' + item['path'])
    return current, old


def finalize():
    baseline = json.loads((ARCHIVE / 'ARCHIVE.json').read_text(encoding='utf8'))
    for item in baseline['files']:
        require(sha(ARCHIVE / item['path']) == item['sha256'], 'Published cloud.4 archive changed: ' + item['path'])
    build = read('evidence/cloud-build.json')
    apk = Path(build['artifact'])
    digest = sha(apk)
    require(digest == build['artifact_sha256'] and apk.stat().st_size == build['bytes'], 'APK/build mismatch')
    require(build['signature_verified'] and build['zip_alignment_verified'], 'APK verification failed')
    require(build['build_invocation'] == {'script': 'build-cloud.ps1', 'skip_network': False, 'skip_bridge': False}, 'Requires complete non-skip build')
    require(read('evidence/cloud5-full-build.txt')['artifact_sha256'] == digest, 'Full build log mismatch')
    require((ROOT / 'dist/SHA256SUMS-cloud.txt').read_text(encoding='utf8').split()[0] == digest, 'Checksum mismatch')
    badging = (ROOT / 'evidence/cloud-badging.txt').read_text(encoding='utf8')
    require(f"versionCode='{CODE}'" in badging and f"versionName='{VERSION}'" in badging, 'Wrong package version')
    require(CERT in (ROOT / 'evidence/cloud-signature.txt').read_text(encoding='utf8').lower(), 'Stable certificate changed')
    compiled = build['production_compile']
    hashes(compiled['source_sha256'])
    require(compiled['passed'] and sha(ROOT / compiled['jar']) == compiled['jar_sha256'], 'Java compile binding mismatch')
    network = read('cloud-network/build/test-results.json')
    runtime = read('cloud-network/build/runtime-jars.json')
    require(network['ok'] and network['assertions'] == 3531 and not network['real_steam'] and not network['android_device'], 'Network suite incomplete')
    require(network['network_sha256'] == runtime['network_sha256'] == compiled['network_jar_sha256'] == sha(ROOT / 'cloud-network/build/network.jar'), 'Network jar/test/build mismatch')
    for item in runtime['artifacts']:
        require(sha(item['path']) == item['sha256'], 'Runtime dependency changed')
    require('RESULT: 16 tests passed; 0 platform capability skips.' in (ROOT / 'evidence/bridge-build-tests.txt').read_text(encoding='utf8'), 'Bridge suite failed')
    core = (ROOT / 'evidence/core-tests-jvm.txt').read_text(encoding='utf8')
    for marker in ('PASS: 293 assertions;', 'PASS SaveValidator: 66 assertions;', 'PASS: 10 directory-swap assertions;'):
        require(marker in core, 'Core suite incomplete')
    python = (ROOT / 'evidence/python-tests-cloud5.txt').read_text(encoding='utf8')
    count = re.search(r'Ran (\d+) tests', python)
    require(count and int(count[1]) >= 39 and re.search(r'^OK\s*$', python, re.M) and 'FAILED' not in python, 'Python suite incomplete')
    audit = read('evidence/apk-final-independent-review.json')
    require(audit['ok'] and not audit['errors'] and len(audit['checks']) == 10 and audit['checks'][0]['details']['sha256'] == digest, 'Final APK review mismatch')
    for name, value in audit['review_source_sha256'].items():
        require(sha(ROOT / 'evidence' / name) == value, 'APK reviewer changed')
    auth, old_auth = review_pair('mobile-approval', 'cloud4-baseline', 'actual_full_authenticator_source', 'run_mobile_approval_review.py')
    require(auth['actual_coordinator_source'] and old_auth['actual_coordinator_source'], 'Actual coordinator coverage missing')
    require(auth['shared_helper_sha256'] == old_auth['shared_helper_sha256'] == sha(ROOT / 'tools/review-harnesses/run_login_reentry_review.py'), 'Authenticator shared helper changed')
    require(len(auth['cases']) >= 37 and auth['assertions'] >= 264, 'Authentication/mode coverage incomplete')
    require(Path(old_auth['source'][0]['path']).resolve().is_relative_to(ARCHIVE), 'Authenticator baseline must be frozen cloud.4')
    require(any(c['name'] == 'phone_only_approval_automatically_completes_public_login' and not c['ok'] for c in old_auth['cases']), 'Original phone-only approval defect not reproduced')
    facade, old_facade = review_pair('login-reentry', 'cloud3-baseline', 'actual_facade_source', 'run_login_reentry_review.py')
    require(len(facade['cases']) >= 15 and facade['assertions'] >= 61, 'Facade reentry coverage incomplete')
    require(sum(not c['ok'] and 'A cloud operation is already in progress' in c.get('message', '') for c in old_facade['cases']) == 5, 'Original facade busy failures not reproduced')
    modes, old_modes = review_pair('login-reentry', 'modes-cloud4-baseline', 'actual_facade_source', 'run_login_reentry_review.py', 'modes-current')
    require(len(modes['cases']) == 19 and modes['assertions'] == 73, 'Facade mode dispatch coverage incomplete')
    require(Path(old_modes['source'][0]['path']).resolve().is_relative_to(ARCHIVE), 'Facade mode baseline must be frozen cloud.4')
    login_ui = read('build/fragment-login-validation/result.json')
    require(login_ui['passed'] and login_ui['assertions'] >= 56 and login_ui['method_count'] >= 18, 'Login UI behavior coverage incomplete')
    require(login_ui['fragment_sha256'] == sha(ROOT / 'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java'), 'Login UI source changed')
    require(login_ui['harness_sha256'] == sha(ROOT / 'tools/test_cloud_fragment_login_methods.py'), 'Login UI runner changed')
    text_buttons = read('build/fragment-text-button-validation/source-binding.json')
    require(text_buttons['fragment_sha256'] == login_ui['fragment_sha256'], 'Theme/button source binding changed')
    for name in ('runtime', 'ipc', 'schedule', 'queue'):
        result = read('evidence/cloud5-runtime-regression/' + name + '/result.json')
        require(result['passed'], 'Host regression failed: ' + name)
        if 'source_sha256' in result:
            hashes(result['source_sha256'])
        for source, value in result.get('production', {}).items():
            require(sha(ROOT / 'cloud-android/src/com/sync/cinderbox/cloud' / source) == value, 'IPC source changed')
    require(read('evidence/cloud5-runtime-regression/ipc/result.json')['harness_sha256'] == sha(ROOT / 'tools/review-harnesses/run_ipc_review.py'), 'IPC runner changed')
    ui = read('evidence/cloud-ui-cloud.5-final/login-result.json')
    basic = read('evidence/cloud-ui-cloud.5-final/basic-result.json')
    require(ui['ok'] and ui['apk_sha256'] == basic['apk_sha256'] == digest, 'UI artifact mismatch')
    require(ui['authenticated_session_observed'] and ui['authenticated_session_preserved'] and ui['four_tab_navigation_preserved'] and len(ui['login_reopen_checks']) == 3 and not ui['cloud_fatal'], 'Saved-session UI check failed')
    require(ui['three_explicit_methods_verified'] and ui['no_authentication_action_clicked'], 'Login selector navigation unverified')
    require(not any(ui[k] for k in ('session_logout_or_clear', 'real_steam_login', 'explicit_cloud_write_initiated', 'game_entered')), 'Device check scope changed')
    require(ui['script_sha256'] == sha(ROOT / 'evidence/cloud5-ui-review.py'), 'UI runner changed')
    require(not basic['companion_installed'] and basic['original_installed'] and ui['main_pid'] != ui['cloud_pid'], 'Coexistence/process check failed')
    exclusions = {'build', 'bin', 'obj', 'artifacts', '__pycache__', '.tooling', '.gradle'}
    extensions = {'.java', '.kt', '.py', '.ps1', '.cs', '.csproj', '.json', '.md', '.txt', '.Companion'}
    sources = [p for folder in ('cloud-core', 'cloud-network', 'cloud-android', 'bridge', 'tools') for p in (ROOT / folder).rglob('*') if p.is_file() and p.suffix in extensions and not set(p.relative_to(ROOT).parts) & exclusions]
    sources.extend(ROOT / name for name in ('build-cloud.ps1', 'build-host.ps1'))
    evidence = [ROOT / 'evidence' / name for name in ('cloud-build.json', 'cloud-signature.txt', 'cloud-badging.txt', 'cloud-manifest.txt', 'cloud-d8.txt', 'cloud5-full-build.txt', 'cloud5-full-build-stderr.txt', 'python-tests-cloud5.txt', 'core-tests-jvm.txt', 'network-build-tests.txt', 'bridge-build-tests.txt', 'apk-final-independent-review.json', 'apk-final-independent-signature.txt', 'apk-final-independent-hooks.txt', 'cloud5-final-independent-review-run.txt', 'review_final_apk.py', 'FinalHookSelection.java', 'cloud5-ui-review.py', 'cloud5-ui-review-run.txt', 'cloud5-device-basic.txt')]
    for folder in ('evidence/cloud-ui-cloud.5-final', 'evidence/cloud5-runtime-regression', 'build/review-harnesses/mobile-approval/current', 'build/review-harnesses/mobile-approval/cloud4-baseline', 'build/review-harnesses/login-reentry/current', 'build/review-harnesses/login-reentry/cloud3-baseline', 'build/review-harnesses/login-reentry/modes-current', 'build/review-harnesses/login-reentry/modes-cloud4-baseline', 'build/fragment-login-validation', 'build/fragment-text-button-validation'):
        evidence.extend(p for p in (ROOT / folder).rglob('*') if p.is_file() and p.suffix not in ('.class', '.pyc', '.jar'))
    evidence.extend([ROOT / 'cloud-network/build/network.jar', ROOT / 'cloud-network/build/runtime-jars.json', ROOT / 'cloud-network/build/test-results.json', ROOT / compiled['jar'], ARCHIVE / 'ARCHIVE.json'])
    pub = ROOT.parent / 'Cinderbox-Publish'
    docs = [ROOT / 'README.md', *(pub / name for name in ('README.md', 'integration/Cinderbox-Cloud/README.md', 'integration/Cinderbox-Cloud/BUILDING.md', 'integration/Cinderbox-Cloud/VALIDATION.md'))]
    result = {'schema_version': 3, 'scope': 'cloud.5 explicit login modes and automatic mobile approval; offline actual-source regression plus existing-session navigation, not real phone authentication', 'version_name': VERSION, 'version_code': CODE, 'artifact': str(apk), 'artifact_sha256': digest, 'bytes': apk.stat().st_size, 'certificate_sha256': CERT, 'baseline_release': 'v0.8.1-cloud.4', 'baseline_archive_files_verified': len(baseline['files']), 'verification': {'python_tests': int(count[1]), 'network_assertions': 3531, 'bridge_tests': 16, 'core_assertions': 369, 'authenticator_cases': len(auth['cases']), 'authenticator_assertions': auth['assertions'], 'facade_cases': len(facade['cases']), 'facade_assertions': facade['assertions'], 'apk_static_checks': 10, 'existing_session_login_page_reopens': 3}, 'source_sha256': record(sources), 'document_sha256': record(docs), 'evidence_sha256': record(evidence), 'limitations': ['QR/password/Approve/Guard real authentication not retested: existing user session preserved', 'No new real Steam upload/download/conflict/restore round trip', 'Phone gameplay, SMAPI save events, original Saves isolation, physical ARM64 and 16KB device behavior remain unverified', 'Synthetic timeout tests do not wait the full production five-minute deadline']}
    result['verification'].update(facade_mode_cases=len(modes['cases']), facade_mode_assertions=modes['assertions'], login_ui_assertions=login_ui['assertions'], login_ui_extracted_methods=login_ui['method_count'])
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    result = json.loads(OUTPUT.read_text(encoding='utf8')) if args.verify else finalize()
    require(result['version_name'] == VERSION and sha(result['artifact']) == result['artifact_sha256'], 'Delivered APK changed')
    count = 0
    for key in ('source_sha256', 'document_sha256', 'evidence_sha256'):
        hashes(result[key])
        count += len(result[key])
    print(json.dumps({'ok': True, 'version_name': result['version_name'], 'artifact_sha256': result['artifact_sha256'], 'checked_files': count, 'real_steam_login_retested': False, 'phone_verified': False}, indent=2))


if __name__ == '__main__':
    main()
