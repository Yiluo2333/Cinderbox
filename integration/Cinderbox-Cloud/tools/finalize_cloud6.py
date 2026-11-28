"""Bind cloud.6 sources, scoped checks, documents and the signed test APK.

Reads actual local evidence; does not authenticate, change saves or publish.
The generated metadata stays private and makes no real-phone login claim.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT.parent / 'Cinderbox-Publish'
OUT = ROOT / 'dist/DELIVERY-METADATA.json'
VERSION, CODE = '0.8.1-cloud.6', 113006
CERT = 'f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'

def require(value, message):
    if not value: raise ValueError(message)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8-sig'))

def hashes(values, prefix=ROOT):
    for name, digest in values.items():
        path = Path(name) if Path(name).is_absolute() else prefix / name
        require(path.is_file() and sha(path) == digest, 'Changed input: ' + str(path))

def records(paths):
    return {p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p): sha(p) for p in sorted(set(paths))}

def offline(path):
    result = read(path)
    require(result.get('passed', result.get('ok', False)), 'Failed check: ' + path)
    require(not any(result.get(k, False) for k in ('real_account_used', 'real_network', 'device_used', 'real_steam', 'android_device')), 'Unexpected check scope: ' + path)
    if 'source_sha256' in result: hashes(result['source_sha256'])
    if 'production' in result: hashes(result['production'], ROOT / 'cloud-android/src/com/sync/cinderbox/cloud')
    return result

def auth_review(folder, runner, minimum_cases, minimum_assertions):
    result = offline('build/review-harnesses/' + folder + '/cloud6-final/result.json')
    require(result['compile_exit_code'] == result['run_exit_code'] == 0, folder + ' did not compile/run')
    require(len(result['cases']) >= minimum_cases and result['assertions'] >= minimum_assertions and all(c['ok'] for c in result['cases']), folder + ' incomplete')
    require(result['runner_sha256'] == sha(ROOT / 'tools/review-harnesses' / runner), folder + ' runner changed')
    for item in result['source'] + result['fixtures'] + result['compiler']:
        require(sha(item['path']) == item['sha256'], folder + ' input changed')
    return result

def finalize():
    archive = ROOT / 'evidence/releases/cloud.5-published'
    old = json.loads((archive / 'ARCHIVE.json').read_text(encoding='utf8'))
    require(len(old['files']) == 326, 'Unexpected cloud.5 frozen inventory')
    for item in old['files']:
        p = archive / item['path']
        require(p.stat().st_size == item['bytes'] and sha(p) == item['sha256'], 'Published cloud.5 archive changed: ' + item['path'])
    build = read('evidence/cloud-build.json')
    apk = Path(build['artifact']); digest = sha(apk)
    require(digest == build['artifact_sha256'] and apk.stat().st_size == build['bytes'], 'Build/APK mismatch')
    require(build['signature_verified'] and build['zip_alignment_verified'], 'APK verification incomplete')
    require(build['build_invocation'] == {'script': 'build-cloud.ps1', 'skip_network': False, 'skip_bridge': False}, 'Requires full build')
    require(read('evidence/cloud6-full-build.txt')['artifact_sha256'] == digest, 'Full build log mismatch')
    require((ROOT/'dist/SHA256SUMS-cloud.txt').read_text().split()[0] == digest, 'Checksum mismatch')
    badging = (ROOT/'evidence/cloud-badging.txt').read_text(encoding='utf8')
    require(f"versionCode='{CODE}'" in badging and f"versionName='{VERSION}'" in badging, 'Wrong version')
    require(CERT in (ROOT/'evidence/cloud-signature.txt').read_text().lower(), 'Stable signing certificate changed')
    compiled = build['production_compile']; hashes(compiled['source_sha256'])
    require(compiled['passed'] and sha(ROOT/compiled['jar']) == compiled['jar_sha256'], 'Production compilation mismatch')
    network, runtime = read('cloud-network/build/test-results.json'), read('cloud-network/build/runtime-jars.json')
    require(network['ok'] and network['assertions'] >= 3531 and not network['real_steam'] and not network['android_device'], 'Network checks incomplete')
    require(network['network_sha256'] == runtime['network_sha256'] == compiled['network_jar_sha256'] == sha(ROOT/'cloud-network/build/network.jar'), 'Network build binding mismatch')
    for item in runtime['artifacts']: require(sha(item['path']) == item['sha256'], 'Dependency changed')
    core = (ROOT/'evidence/core-tests-jvm.txt').read_text(encoding='utf8')
    for marker in ('PASS: 293 assertions;', 'PASS SaveValidator: 66 assertions;', 'PASS: 10 directory-swap assertions;', 'PASS SaveDetails: 89 assertions;'):
        require(marker in core, 'Core check incomplete: ' + marker)
    require('RESULT: 16 tests passed; 0 platform capability skips.' in (ROOT/'evidence/bridge-build-tests.txt').read_text(encoding='utf8'), 'Bridge checks incomplete')
    python = (ROOT/'evidence/python-tests-cloud6.txt').read_text(encoding='utf8'); count = re.search(r'Ran (\d+) tests', python)
    require(count and int(count[1]) >= 41 and re.search(r'^OK\s*$', python, re.M) and 'FAILED' not in python, 'Python checks incomplete')
    auth = auth_review('mobile-approval', 'run_mobile_approval_review.py', 43, 290)
    facade = auth_review('login-reentry', 'run_login_reentry_review.py', 25, 92)
    require(auth['shared_helper_sha256'] == sha(ROOT/'tools/review-harnesses/run_login_reentry_review.py'), 'Shared auth helper changed')
    checks = {}
    for name in ('runtime', 'ipc', 'schedule', 'queue'):
        checks[name] = offline('evidence/cloud6-runtime-regression/' + name + '/result.json')
    details = offline('build/review-harnesses/save-details/result.json')
    require(details['actual_runtime_parser_reader'] and details['harness_sha256'] == sha(ROOT/'tools/review-harnesses/run_save_details_review.py'), 'Details runner mismatch')
    for name, digest2 in details['fixture_sha256'].items(): require(sha(ROOT/'tools/review-harnesses'/name) == digest2, 'Details fixture changed')
    background = offline('build/review-harnesses/background-auth/result.json')
    require(background['runner_sha256'] == sha(ROOT/'tools/review-harnesses/run_background_auth_review.py'), 'Background runner changed')
    for suite in ('service', 'runtime'):
        require(background[suite]['ok'] and background[suite]['compile_exit'] == background[suite]['exit_code'] == 0, 'Background suite failed')
        hashes(background[suite]['production_sha256'])
    require(background['service']['android35_compile_exit'] == 0, 'Real Android API compilation failed')
    login = offline('build/fragment-login-validation/result.json')
    fragment = ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java'
    require(login['assertions'] >= 93 and login['method_count'] >= 21 and login['fragment_sha256'] == sha(fragment) and login['harness_sha256'] == sha(ROOT/'tools/test_cloud_fragment_login_methods.py'), 'Login UI binding changed')
    theme = offline('build/fragment-text-button-validation/source-binding.json')
    require(theme['assertions'] >= 501 and theme['fragment_sha256'] == sha(fragment) and theme['harness_sha256'] == sha(ROOT/'tools/test_cloud_fragment_text_buttons.py') and theme['theme_sha256'] == sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudTheme.java'), 'Theme checks/source binding changed')
    viewer = offline('build/fragment-save-viewer-validation/result.json')
    require(viewer['assertions'] >= 69 and viewer['method_count'] >= 38 and viewer['fragment_sha256'] == sha(fragment) and viewer['harness_sha256'] == sha(ROOT/'tools/test_cloud_fragment_save_viewer.py'), 'Viewer UI source binding changed')
    viewer_compile = read('build/fragment-save-viewer-validation/android-compile-result.json')
    require(viewer_compile['passed'] and viewer_compile['exit_code'] == 0 and viewer_compile['fragment_sha256'] == sha(fragment), 'Full Fragment Android 35 compilation incomplete')
    audit = read('evidence/apk-final-independent-review.json')
    require(audit['ok'] and not audit['errors'] and len(audit['checks']) == 10 and audit['checks'][0]['details']['sha256'] == digest, 'Final APK review mismatch')
    for name, value in audit['review_source_sha256'].items(): require(sha(ROOT/'evidence'/name) == value, 'APK reviewer changed')
    ui = read('evidence/cloud-ui-cloud.6-final/ui-result.json')
    require(ui['ok'] and ui['apk_sha256'] == digest and ui['authenticated_session_preserved'] and ui['no_authentication_action_clicked'], 'Device UI check incomplete')
    require(ui['four_tab_navigation_preserved'] and ui['three_explicit_methods_verified'] and ui['advanced_daily_unneeded_marked'] and ui['local_viewer_categories_verified'], 'Requested UI scope incomplete')
    require(ui['import_first_time_marked'] and ui['backup_recovery_only_marked'] and ui['save_bytes_sizes_mtimes_preserved'], 'Daily-use guidance or read-only save check incomplete')
    require(not any(ui[k] for k in ('session_logout_or_clear', 'real_steam_login', 'explicit_cloud_write_initiated', 'game_entered')), 'Device UI scope changed')
    require(ui['script_sha256'] == sha(ROOT/'evidence/cloud6-ui-review.py'), 'Device UI runner changed')
    narrow = read('evidence/cloud-ui-cloud.6-final/narrow/result.json')
    require(narrow['ok'] and narrow['apk_sha256'] == digest and narrow['script_sha256'] == sha(ROOT/'evidence/cloud6-narrow-ui-review.py'), 'Narrow viewer device check/APK binding incomplete')
    require(all(narrow[k] is True for k in ('initial_last_tab_not_fully_visible','selected_last_tab_fully_visible_after_render','read_only_viewer_observed','viewport_restored')), 'Overflowing viewer tab visibility or viewport restoration incomplete')
    require(narrow['authentication_or_save_write_action_clicked'] is False, 'Narrow viewer check scope changed')
    host_style = read('evidence/cloud-ui-cloud.6-final/host-style/result.json')
    require(host_style['ok'] and host_style['apk_sha256'] == digest and host_style['fragment_sha256'] == sha(fragment) and host_style['script_sha256'] == sha(ROOT/'evidence/cloud6-host-style-review.py'), 'Host-style device check/APK/source binding incomplete')
    require(all(host_style[k] is True for k in ('host_palette_consistent','cloud_background_and_card_match_host','cloud_filled_button_accent_matches_host','cloud_title_aligned_with_host')), 'Current emulator theme actual-host style comparison incomplete')
    require(host_style['authentication_or_save_write_action_clicked'] is False, 'Host-style device check scope changed')
    for name, image_digest in host_style['screenshots_sha256'].items():
        require(sha(ROOT/'evidence/cloud-ui-cloud.6-final/host-style'/(name+'.png')) == image_digest, 'Host-style screenshot changed: ' + name)
    prepare = read('evidence/cloud6-auth-prepare-device/result.json')
    prepare_build = read('build/review-harnesses/auth-prepare-device/build-result.json')
    prepare_runner = ROOT/'tools/review-harnesses/run_auth_prepare_device_smoke.py'
    require(prepare['ok'] and prepare['target_package'] == 'com.sync.cinderbox' and prepare['target_apk_sha256'] == digest, 'Preparation-only device check/APK binding incomplete')
    require(prepare_build['ok'] and prepare_build['signature_verified'] and prepare_build['built_against_android35'] and prepare_build['runner_sha256'] == sha(prepare_runner), 'Preparation-only test APK build binding incomplete')
    require(CERT in (ROOT/'build/review-harnesses/auth-prepare-device/signature.txt').read_text(encoding='utf8').lower(), 'Preparation-only test APK signing certificate changed')
    prepare_apk = Path(prepare_build['apk'])
    require(prepare_apk.stat().st_size == prepare_build['bytes'] and sha(prepare_apk) == prepare_build['sha256'] == prepare['test_apk_sha256'], 'Preparation-only test APK changed')
    require(prepare_build['source_sha256'] == sha(ROOT/'build/review-harnesses/auth-prepare-device/src/com/sync/cinderbox/authprepare/review/PrepareInstrumentation.java'), 'Preparation instrumentation source changed')
    require(all(prepare[k] is False for k in ('target_data_cleared','direct_target_private_storage_access','save_storage_accessed','manual_authentication_executed','cloud_operations_dispatched','manual_or_real_login_acceptance_verified')), 'Preparation-only device scope changed')
    require(all(prepare_build[k] is False for k in ('real_account_used','manual_authentication_executed','cloud_operations_dispatched','save_storage_accessed')), 'Preparation-only build scope changed')
    require(all(prepare[k] is True for k in ('active_foreground_observed','active_started_observed','home_key_sent','background_foreground_observed','background_wakelock_observed','foreground_removed_after_prep','wakelock_released_after_prep')), 'Foreground preparation/resources device check incomplete')
    prepared = prepare['instrumentation_result']
    require(prepare['instrumentation_exit'] == 0 and prepare['test_uninstall'] == 'Success' and all(prepared[k] == 'true' for k in ('ok','positiveToken','prepareCalledOnce','preparedForeground','preparedStarted')), 'Preparation instrumentation incomplete')
    require(all(prepared[k] == 'false' for k in ('sentAuthenticationIpc','sentCloudOrSaveIpc','expiredForeground','expiredStarted')), 'Preparation instrumentation scope or expiry changed')
    require(int(prepared['observedElapsedMs']) >= 10_000, 'Preparation expiry was observed before its 10-second deadline')
    excludes = {'build','bin','obj','artifacts','__pycache__','.tooling','.gradle'}
    extensions = {'.java','.kt','.py','.ps1','.cs','.csproj','.json','.md','.txt','.Companion'}
    sources = [p for folder in ('cloud-core','cloud-network','cloud-android','bridge','tools') for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in extensions and not set(p.relative_to(ROOT).parts)&excludes]
    sources.extend(ROOT/n for n in ('build-cloud.ps1','build-host.ps1'))
    docs = [ROOT/'README.md', *(PUB/n for n in ('README.md','integration/ATTRIBUTION.md','integration/Cinderbox-Cloud/README.md','integration/Cinderbox-Cloud/BUILDING.md','integration/Cinderbox-Cloud/VALIDATION.md'))]
    evidence = [ROOT/'evidence'/n for n in ('cloud-build.json','cloud-signature.txt','cloud-badging.txt','cloud-manifest.txt','cloud-d8.txt','cloud6-full-build.txt','cloud6-full-build-stderr.txt','python-tests-cloud6.txt','core-tests-jvm.txt','network-build-tests.txt','bridge-build-tests.txt','apk-final-independent-review.json','apk-final-independent-signature.txt','apk-final-independent-hooks.txt','review_final_apk.py','FinalHookSelection.java','cloud6-ui-review.py','cloud6-narrow-ui-review.py','cloud6-host-style-review.py','release-notes-cloud6.md','cloud6-user-feedback.json')]
    for folder in ('evidence/cloud6-runtime-regression','evidence/cloud-ui-cloud.6-final','evidence/cloud6-auth-prepare-device','build/review-harnesses/mobile-approval/cloud6-final','build/review-harnesses/login-reentry/cloud6-final','build/review-harnesses/save-details','build/review-harnesses/background-auth','build/fragment-login-validation','build/fragment-text-button-validation','build/fragment-save-viewer-validation'):
        evidence.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix not in ('.class','.jar','.pyc'))
    for optional in ('evidence/rea-cloud6-package.json','evidence/github-publish-cloud6/public-api.json'):
        if (ROOT/optional).is_file(): evidence.append(ROOT/optional)
    evidence.extend([ROOT/'cloud-network/build/network.jar',ROOT/'cloud-network/build/runtime-jars.json',ROOT/'cloud-network/build/test-results.json',ROOT/compiled['jar'],archive/'ARCHIVE.json'])
    evidence.extend(ROOT/'build/review-harnesses/auth-prepare-device'/name for name in ('build-result.json','signature.txt','AndroidManifest.xml','src/com/sync/cinderbox/authprepare/review/PrepareInstrumentation.java'))
    evidence.append(prepare_apk)
    result = {'schema_version':4,'version_name':VERSION,'version_code':CODE,'artifact':str(apk),'artifact_sha256':digest,'bytes':apk.stat().st_size,'certificate_sha256':CERT,'baseline_release':'v0.8.1-cloud.5','baseline_archive_files_verified':len(old['files']),
        'verification':{'python_tests':int(count[1]),'network_assertions':network['assertions'],'core_assertions':458,'bridge_tests':16,'authenticator_cases':len(auth['cases']),'authenticator_assertions':auth['assertions'],'facade_cases':len(facade['cases']),'facade_assertions':facade['assertions'],'login_ui_assertions':login['assertions'],'login_ui_actual_methods':login['method_count'],'theme_ui_assertions':theme['assertions'],'viewer_ui_assertions':viewer['assertions'],'viewer_ui_actual_methods':viewer['method_count'],'background_service_cases':background['service']['cases'],'background_service_assertions':background['service']['assertions'],'runtime_auth_cases':background['runtime']['cases'],'runtime_auth_assertions':background['runtime']['assertions'],'apk_static_checks':10,'narrow_emulator_viewer_overflow_verified':True,'current_emulator_theme_actual_host_style_consistency_verified':True,'device_foreground_preparation_only_verified':True,'real_phone_authentication_verified':False},
        'scope':'Cloud.6 offline actual-source checks, preserved-session read-only MuMu UI with actual-host style comparison in the current emulator theme and a temporary 720x720 emulator viewport, and real Android 10-second foreground-preparation expiry/resources only; emulator checks do not establish phone acceptance',
        'source_sha256':records(sources),'document_sha256':records(docs),'evidence_sha256':records(evidence),
        'limitations':['Real phone background Steam approval remains to be tested by user; existing authenticated session preserved','Actual-host pixel palette and title alignment comparison covers the current emulator theme only; other themes and physical phone rendering are not device acceptance claims','Temporary 720x720 emulator viewport covers overflowing viewer tab selection only; it is not a physical phone layout test','Device foreground preparation smoke covers the 10-second pre-authentication window only, not the 330-second authentication deadline or real Steam approval','No new real Steam upload/download/conflict/restore round trip','No phone gameplay/SMAPI save-event/Saves isolation/physical ARM64/16KB acceptance claim','Synthetic authentication timeouts do not establish full production deadline behavior','Save viewer supports bounded standard save fields; unknown or mod-specific records may be omitted']}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--verify',action='store_true');args=parser.parse_args()
    result=json.loads(OUT.read_text(encoding='utf8')) if args.verify else finalize()
    require(result['version_name']==VERSION and sha(result['artifact'])==result['artifact_sha256'],'Delivered artifact changed')
    for key in ('source_sha256','document_sha256','evidence_sha256'): hashes(result[key])
    print(json.dumps({'ok':True,'version_name':VERSION,'artifact_sha256':result['artifact_sha256'],'checked_files':sum(len(result[k]) for k in ('source_sha256','document_sha256','evidence_sha256')),'real_phone_authentication_verified':False},indent=2))

if __name__=='__main__':main()
