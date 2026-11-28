"""Bind the signed test APK, verified results, sources and documents in one manifest.

Run after the full build, independent APK audit, local reviews and device UI smoke.
This never signs an APK, changes a session, or marks phone/real-cloud acceptance passed.
"""
from pathlib import Path
import argparse, hashlib, json, re

ROOT=Path(__file__).resolve().parents[1]
CERT='f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'
ORIGINAL_SHA='3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b'
VERSION_NAME='0.8.1-cloud.3'
VERSION_CODE=113003
UI_DIRECTORY='evidence/cloud-ui-cloud.3-final'
UI_REQUIRED=(
    'original_installed','bottom_navigation_four_items','cloud_fragment_opened','same_host_activity',
    'toolbar_back','system_back','switch_original_tabs','reselect_previous_tab','cloud_tab_state_restored',
    'activity_recreation_restored','theme_light_verified','theme_dark_verified',
    'theme_bumblebee_verified','landscape_verified','farm_list_visible','cloud_status_visible',
    'diagnostics_visible','scheduler_retry_clicked',
    'periodic_job_registered','scheduler_status_visible')

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8-sig'))
def require(value,message):
    if not value:raise RuntimeError(message)

def validate_stale_note_review(repair,ipc,ipc_result,network):
    runtime=sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java')
    require(repair['passed'] is True and repair['status']=='PASS_STALE_CONTEXT_NOTE_REVIEW' and repair['runtime_sha256']==runtime==ipc['production_runtime_sha256'],'Stale-context-note repair is absent or for a different Runtime')
    require(repair['ipc_assertions']==334 and repair['new_ipc_assertions']==70 and repair['before_after_harness_identical'] is True and repair['before_after_java_fixture_identical'] is True,'Stale-context-note before/after fixture contract changed')
    before=repair['before'];after=repair['after']
    require(before['compile_exit']==0 and before['exit_code']==1 and before['passed'] is False and 'global_healthy=false event_healthy=false' in before['stdout'] and 'must not overwrite healthy global note' in before['stderr'],'Stale-context-note baseline did not show the precise regression')
    require(after['compile_exit']==0 and after['exit_code']==0 and after['passed'] is True and after['assertions']==334 and 'global_healthy=true event_healthy=true' in after['stdout'],'Stale-context-note repaired regression did not pass')
    require(before['production']['CloudRuntime.java']==repair['before_runtime_sha256']!=runtime and after['production']['CloudRuntime.java']==runtime,'Stale-context-note before/after Runtime binding failed')
    require(before['test_source_sha256']==after['test_source_sha256']==repair['test_source_sha256']==sha(ROOT/'tools/review-harnesses/run_ipc_review.py') and before['generated_ipc_fixture_sha256']==after['generated_ipc_fixture_sha256']==repair['generated_ipc_fixture_sha256'],'Stale-context-note before/after test source differs')
    require(repair['generated_ipc_fixture_sha256']==sha(ROOT/'evidence/cloud3-stale-context-note/IpcReviewTest.java') and all(item['production'][name]==ipc_result['production'][name] for item in (before,after) for name in ('CloudIpc.java','SnapshotQueueGate.java')),'Stale-context-note fixture or unchanged IPC/gate source is stale')
    require(all(item[name] is False for item in (repair,before,after) for name in ('real_account_used','device_used','http')),'Stale-context-note simulated review claims live access')
    behaviors={'healthy_note_and_observer_preserved_on_stale_unbound_list','stale_request_still_errors_with_actual_scope','stale_request_zero_network_reads_writes_or_auth','stale_reply_no_farm_queue_or_session_payload','subsequent_correct_list_succeeds','ordinary_exception_still_updates_note_and_event'}
    require(repair['production_change']['only_catch_line_changed'] is True and set(repair['verified_behavior'])==behaviors and all(value is True for value in repair['verified_behavior'].values()),'Stale-context-note production scope or verified behavior changed')
    require(len(repair['source_sha256'])==19 and len(repair['evidence_sha256'])>=58,'Stale-context-note source/evidence inventory is incomplete')
    for name,digest in repair['source_sha256'].items():require(sha(ROOT/name)==digest,'Stale-context-note reviewed source changed: '+name)
    for name,digest in repair['evidence_sha256'].items():require(sha(ROOT/name)==digest,'Stale-context-note evidence changed: '+name)
    standard=repair['standard_ipc']
    require(standard['passed'] is True and standard['assertions']==334 and sha(ROOT/standard['path'])==standard['sha256'] and sha(ROOT/standard['output_path'])==standard['output_sha256'] and read(standard['path'])==ipc_result,'Stale-context-note standard IPC evidence changed')
    require(ipc['stale_context_note_review']=='evidence/cloud3-stale-context-note/audit.json' and ipc['stale_context_note_review_sha256']==sha(ROOT/ipc['stale_context_note_review']) and ipc['current_runtime_tests_rerun'] is True,'IPC review is not bound to the current stale-context-note audit')
    counts={'runtime':42,'paths':36,'hooks':31,'queue':18,'schedule':25}
    require({item['name']:item['assertions'] for item in repair['regressions']}==counts and ipc['rerun_assertions']=={**counts,'ipc':334},'Stale-context-note current regression inventory changed')
    for item in repair['regressions']:
        require(item['passed'] is True and sha(ROOT/item['raw_result_path'])==item['raw_result_sha256'] and read(item['raw_result_path'])==item['raw_result'] and item['raw_result']['passed'] is True and sha(ROOT/item['log_path'])==item['log_sha256'] and sha(ROOT/item['harness'])==item['harness_sha256'],'Stale-context-note actual regression evidence changed: '+item['name'])
    compile=repair['android_api_compile']
    require(compile['result']==ipc['android_api_compile'] and compile['result']['passed'] is True and compile['result']['compiled_class_count']==26 and compile['result']['network_jar_sha256']==network['network_sha256'],'Stale-context-note Android API compile is for different production inputs')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--verify',action='store_true');args=parser.parse_args()
    metadata=ROOT/'dist/DELIVERY-METADATA.json'
    if args.verify:
        result=json.loads(metadata.read_text(encoding='utf-8'))
        require(sha(Path(result['artifact']))==result['artifact_sha256'],'APK changed after delivery manifest')
        require(sha(Path(result['original_apk']))==result['original_apk_sha256'],'Original host APK changed')
        checked=0
        for category in ('source_sha256','document_sha256','evidence_sha256'):
            for name,digest in result[category].items():
                p=Path(name) if Path(name).is_absolute() else ROOT/name
                require(p.is_file() and sha(p)==digest,'Delivery input changed: '+name);checked+=1
        print(json.dumps({'ok':True,'artifact_sha256':result['artifact_sha256'],'checked_files':checked,'phone_verified':False,'real_steam_sync_verified':False},indent=2));return
    build=read('evidence/cloud-build.json');apk=Path(build['artifact']);digest=sha(apk)
    original=ROOT.parent/'Cinderbox-v0.8.1.apk'
    require(sha(original)==ORIGINAL_SHA==build['source_sha256'],'Original host APK changed')
    audit=read('evidence/apk-final-independent-review.json');ui=read(UI_DIRECTORY+'/result.json')
    network=read('cloud-network/build/test-results.json');queue=read('evidence/queue-recovery-review/cloud3-ipc.json');schedule=read('evidence/cloud-schedule-review-fixed.json')
    require(digest==build['artifact_sha256'],'APK differs from build record')
    require(audit['ok'] and not audit['errors'],'Independent APK checks failed')
    for name,source_digest in audit['review_source_sha256'].items():
        require(sha(ROOT/'evidence'/name)==source_digest,'Independent APK reviewer changed after review: '+name)
    require(any(isinstance(c.get('details'),dict) and c['details'].get('sha256')==digest for c in audit['checks']),'Independent audit is for a different APK')
    require(ui['ok'] and ui['apk_sha256']==digest,'Device UI result is for a different APK or failed')
    require(not ui['real_steam_login'] and not ui['real_cloud_writes'] and not ui['game_entered'],'Unexpected real-account/game claim')
    require(all(ui.get(name) is True for name in UI_REQUIRED),'Required cloud.3 device UI checks did not pass: '+', '.join(name for name in UI_REQUIRED if ui.get(name) is not True))
    qr_retested=ui.get('qr_received') is True and ui.get('qr_fully_visible') is True
    qr_session_skip=(ui.get('authenticated_session_observed') is True and ui.get('authenticated_session_preserved') is True and ui.get('qr_received') is False and ui.get('qr_fully_visible') is False and ui.get('qr_not_retested_reason')=='existing user-authenticated session retained')
    require(qr_retested or qr_session_skip,'Final APK QR evidence must be current, or explicitly skipped to preserve an observed authenticated user session')
    require(not ui['companion_installed'] and not ui['cloud_fatal'] and ui['main_pid']!=ui['cloud_pid_after_qr'],'Device process/isolation checks failed')
    require(all(isinstance(ui.get(name),int) and ui[name]>0 for name in ('main_pid','cloud_pid_after_qr')),'Device process IDs are missing')
    require(build['cloud_code_compiled'] and build['hooks']['hooks']==6,'Cloud.3 requires the six-hook production build')
    invocation=build.get('build_invocation',{})
    require(invocation.get('script')=='build-cloud.ps1' and invocation.get('skip_network') is False and invocation.get('skip_bridge') is False,'Delivery requires recorded non-skip network and Bridge builds')
    hook_checks=[c for c in audit['checks'] if c['name']=='six_hook_audit_filtered_host_and_actual_final_multidex']
    require(len(hook_checks)==1 and hook_checks[0]['ok'],'Independent six-hook final DEX audit did not pass')
    hook_manifest=read('evidence/dex-hooks/audit-manifest.json')
    require(hook_manifest['hooks']==6 and hook_manifest['patcherSha256']==sha(ROOT/'tools/DexHostPatch.java'),'Six-hook source evidence is stale')
    if qr_retested:
        qr=(ROOT/'evidence/qr-screen-decode.txt').read_text(encoding='utf-8')
        require(all(marker in qr for marker in ('QR_SCREEN_DECODED=true','format=QR_CODE','origin=https://s.team','payload_withheld=true','apk_sha256='+digest)),'Displayed QR decode evidence did not pass for this final APK')
    require(network['ok'] and network['cloud_rpc_result_checks'] and network['android_crypto_runtime'] and network['cloud_download_checks'],'Network checks failed')
    require(network['assertions']==3531 and network['cloud_rpc_result_assertions']==2866 and network['cloud_download_assertions']==573 and network['cloud_download_cases']==67 and network['cloud_download_http']=='synthetic','Unexpected network/download assertion count')
    network_manifest=read('cloud-network/build/runtime-jars.json')
    require(network['network_sha256']==network_manifest['network_sha256']==sha(ROOT/'cloud-network/build/network.jar'),'Network tests are for a different production jar')
    download_review=read('evidence/cloud-download-review/audit.json')
    require(download_review['passed'] and download_review['status']=='PASS_SYNTHETIC_DOWNLOAD_COMPATIBILITY_REVIEW' and download_review['network_sha256']==network['network_sha256'] and download_review['network_tests']==network,'Download compatibility review is stale or failed')
    require(download_review['baseline']['compile_exit']==0 and download_review['baseline']['exit_code']==1 and download_review['baseline']['failures']==56 and download_review['fixed']['passed'] and download_review['fixed']['cases']==67 and download_review['fixed']['assertions']==573,'Download before/after regression evidence is incomplete')
    require(download_review['before_after_test_source_identical'] and download_review['baseline']['test_source_sha256']==download_review['fixed']['test_source_sha256']==sha(ROOT/'cloud-network/src/test/kotlin/com/sync/cinderbox/cloud/network/SteamCloudDownloadTest.kt'),'Download before/after test source changed')
    require(len(download_review['source_sha256'])==9 and len(download_review['evidence_sha256'])>=17,'Download review source/evidence inventory is incomplete')
    for name,source_digest in download_review['source_sha256'].items():
        require(sha(ROOT/name)==source_digest,'Download production/test source changed after review: '+name)
    for name,evidence_digest in download_review['evidence_sha256'].items():
        require(sha(ROOT/name)==evidence_digest,'Download review evidence changed: '+name)
    live_download=read('evidence/cloud3-live-download-mismatch/initial-report.json')
    user_retest=read('evidence/cloud3-live-download-mismatch/user-retest.json')
    require(download_review['actual_download_body_captured'] is False and download_review['root_cause_proven'] is False and live_download['actual_download_body_captured'] is False and live_download['root_cause_proven'] is False,'The live report must not claim captured payload or a proved root cause')
    require(download_review['live_user_case_status']==user_retest['status']=='user_reported_download_success' and download_review['user_retest']==user_retest and user_retest['user_confirmed_download_success'] is True and user_retest['network_sha256']==network['network_sha256'],'User download report is absent or for a different network build')
    require(all(user_retest[name] is False for name in ('agent_performed_download','actual_download_body_captured','root_cause_proven','full_cloud_roundtrip_verified','final_apk_retest')),'User download report must retain its prior-candidate limited scope')
    require(queue['passed'] and queue['production_sqlite_migration']['passed'] and schedule['passed'],'Queue/schedule reviews failed')
    require(queue['runtime_sha256']==sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java'),'Queue review is for a different Runtime source')
    for name,source_digest in schedule['source_sha256'].items():
        require(sha(ROOT/name)==source_digest,'Schedule review source changed: '+name)
    ipc=read('evidence/cloud3-runtime-ipc/audit.json');ipc_result=read('evidence/cloud3-runtime-ipc/result.json')
    stale_note=read('evidence/cloud3-stale-context-note/audit.json')
    require(ipc['ipc']['passed'] and ipc['ipc']['assertions']==334 and ipc_result['passed'],'Cloud.3 IPC review failed')
    require(ipc['production_runtime_sha256']==sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java')==ipc_result['production']['CloudRuntime.java'],'IPC Runtime evidence is stale')
    require(ipc['production_ipc_sha256']==sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudIpc.java')==ipc_result['production']['CloudIpc.java'],'IPC protocol evidence is stale')
    validate_stale_note_review(stale_note,ipc,ipc_result,network)
    require(ipc['android_api_compile']['passed'] and all(r['passed'] for r in ipc['regressions']),'IPC Android API compile or regressions failed')
    for regression in ipc['regressions']:
        require(sha(ROOT/regression['upstream_evidence'])==regression['upstream_sha256'],'IPC regression result changed after review: '+regression['name'])
    fragment_review=read('evidence/cloud3-runtime-ipc/fragment-review.json')
    require(fragment_review['status']=='PASS_STATIC_REVIEW' and fragment_review['fragment_sha256']==sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java') and fragment_review['runtime_sha256']==ipc['production_runtime_sha256'],'Fragment IPC source review is stale')
    for name,source_digest in ipc['harness_sha256'].items():
        require(sha(ROOT/name)==source_digest,'IPC harness changed after review: '+name)
    for name,source_digest in ipc['android_api_compile']['source_sha256'].items():
        require(sha(ROOT/name)==source_digest,'IPC Android compile source changed after review: '+name)
    theme=read('evidence/cloud3-navigation-theme/audit.json')
    require(theme['status']=='PASS' and theme['tests']['theme']['exitCode']==0 and theme['tests']['theme']['assertions']>=882 and theme['tests']['theme']['originalAssetThemes']==15,'Theme compatibility review failed')
    require(theme['tests']['navigation']['exitCode']==0 and theme['tests']['navigation']['assertions']>=66,'Navigation lifecycle review failed')
    text_buttons=theme['tests']['textButtons']
    require(text_buttons['exitCode']==0 and text_buttons['assertions']>=111 and text_buttons['originalAssetThemes']==15 and text_buttons['cardCallSites']==12 and text_buttons['destructiveLogoutOverridePreserved'] is True,'Fragment page/card text-button contrast review failed')
    ordinal=theme['tests']['ordinal']
    require(ordinal['exitCode']==0 and ordinal['scalarFolds']==1112064 and ordinal['orderingAssertions']>=11199 and ordinal['sortedNames']>=11200 and ordinal['sourceSha256']==sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudTheme.java'),'Theme OrdinalIgnoreCase compatibility review failed')
    for item in theme['sources'].values():
        require(sha(ROOT/item['path'])==item['sha256'],'Theme/navigation source changed after review: '+item['path'])
    for item in theme['tests'].values():
        require(item['exitCode']==0 and sha(ROOT/item['log'])==item['logSha256'],'Theme/navigation execution log changed after review')
    host=read('evidence/host-hook-and-lease-review.json')
    require(host['apk_sha256']==digest and host['production_javac_passed'],'Host source review is for a different APK or failed')
    for path_key,sha_key in (('production_compile_evidence','production_compile_evidence_sha256'),('production_compile_jar','production_compile_jar_sha256'),('full_non_skip_build_log','full_non_skip_build_log_sha256'),('aggregation_script','aggregation_script_sha256')):
        require(sha(ROOT/host[path_key])==host[sha_key],'Host build input changed after review: '+host[path_key])
    require(host['production_compile_evidence']=='evidence/cloud-build.json' and host['independent_apk_review_sha256']==sha(ROOT/'evidence/apk-final-independent-review.json'),'Host build or APK audit binding is stale')
    full_build=json.loads((ROOT/host['full_non_skip_build_log']).read_text(encoding='utf-8-sig'))
    require(full_build['artifact_sha256']==digest and full_build['bytes']==apk.stat().st_size,'Full-build log is for a different APK')
    require(set(host['test_result_evidence'])=={'runtime','paths','hooks','queue','schedule','ipc'},'Host review test inventory is incomplete')
    for name,item in host['test_result_evidence'].items():
        require(sha(ROOT/item['path'])==item['sha256'] and read(item['path'])==host['test_results'][name] and host['test_results'][name]['passed'],'Host test result changed after review: '+name)
    for name,source_digest in host['test_script_sha256'].items():
        require(sha(ROOT/name)==source_digest,'Host test harness changed after review: '+name)
    production={p.relative_to(ROOT).as_posix() for folder in ('cloud-core/src/main/java','cloud-android/src') for p in (ROOT/folder).rglob('*.java')}
    require(production==set(host['source_sha256']) and len(production)==host['production_sources'],'Host production source inventory changed after review')
    compiled=build.get('production_compile',{})
    require(compiled.get('passed') is True and compiled.get('java_target')==11 and compiled.get('source_sha256')==host['source_sha256'] and compiled.get('jar')==host['production_compile_jar'] and compiled.get('jar_sha256')==host['production_compile_jar_sha256'] and compiled.get('network_jar_sha256')==network['network_sha256'],'Final build did not bind the exact production sources and compile jars')
    page_sources={'cloud-android/src/com/sync/cinderbox/cloud/'+name+'.java' for name in ('CloudFragment','CloudNavigation','CloudTheme')}
    require(page_sources<=production and 'cloud-android/src/com/sync/cinderbox/cloud/CloudActivity.java' not in production,'Cloud.3 page source inventory is incomplete')
    fragment=(ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java').read_text(encoding='utf-8')
    require('import androidx.fragment.app.Fragment;' in fragment and 'class CloudFragment extends Fragment' in fragment,'Cloud page is not the production AndroidX Fragment')
    for name,source_digest in host['source_sha256'].items():
        require(sha(ROOT/name)==source_digest,'Host production source changed after review: '+name)
    for name in ('runtime','paths','hooks'):
        local=read('evidence/cloud-'+name+'-review.json')
        require(local['passed'] and local['apk_sha256']==digest,'Local review failed or is for a different APK: '+name)
        for path,source_digest in local['production_source_sha256'].items():
            require(sha(ROOT/path)==source_digest,'Local review source changed: '+path)
    signature=(ROOT/'evidence/cloud-signature.txt').read_text(encoding='utf-8')
    require(CERT in signature.lower() and build['signature_verified'] and build['zip_alignment_verified'],'Signature identity/verification failed')
    badging=(ROOT/'evidence/cloud-badging.txt').read_text(encoding='utf-8')
    require(f"versionCode='{VERSION_CODE}'" in badging and f"versionName='{VERSION_NAME}'" in badging,'Wrong delivery version')
    require((ROOT/'dist/SHA256SUMS-cloud.txt').read_text().split()[0]==digest,'SHA256SUMS mismatch')
    python_text=(ROOT/'evidence/python-tests-final.txt').read_text(encoding='utf-8');python_count=re.search(r'Ran (\d+) tests',python_text)
    require('FAILED' not in python_text and python_count and int(python_count.group(1))>=35 and re.search(r'^OK\s*$',python_text,re.MULTILINE),'Python test evidence incomplete')
    bridge_text=(ROOT/'evidence/bridge-build-tests.txt').read_text(encoding='utf-8')
    require('RESULT: 16 tests passed; 0 platform capability skips.' in bridge_text,'Bridge test evidence incomplete')
    core_log=ROOT/'evidence/core-tests-jvm.txt'
    core_text=core_log.read_text(encoding='utf-8')
    for marker in ('PASS: 293 assertions;', 'PASS SaveValidator: 66 assertions;', 'PASS: 10 directory-swap assertions;'):
        require(marker in core_text,'Core test evidence incomplete: '+marker)
    protection=read('evidence/acceptance-protection-audit/audit.json')
    suite=protection['standard_full_suite']
    require(protection['compile_exit']==0 and protection['run_exit']==0 and protection['new_acceptance_assertions']==145,'Acceptance protection checks failed')
    require(suite['exit_code']==0 and suite['total_assertions']==369 and suite['log_sha256']==sha(core_log),'Core protection audit is stale')
    for item in protection['files']:
        require(sha(ROOT.parent/item['path'])==item['sha256'],'Protection source changed: '+item['path'])
    android=read('evidence/core-tests-android-private.json')
    require(android['assertions_completed'] and not android['ok'] and not android['process_exit_clean'] and android['exit_code']==139,'Android limitation evidence changed; review it before delivery')
    require('PASS: 293 assertions;' in android['output'],'Android core evidence is stale')
    schema=read('evidence/cloud3-finalizer-schema-review/result.json')
    require(schema['passed'] is True and schema['finalizer_sha256']==sha(Path(__file__)) and schema['build_script_sha256']==sha(ROOT/'tools/build_cloud.py') and schema['host_aggregation_script_sha256']==sha(ROOT/'evidence/refresh-cloud3-host-review.py') and schema['script_sha256']==sha(ROOT/'evidence/cloud3-finalizer-schema-review/review_schema.py'),'Finalizer contract review is stale')
    require(schema['positive_checks']>=6 and schema['negative_mutations_rejected']>=43 and all(schema[name] is False for name in ('delivery_main_called','production_build_run','device_used','real_account_used','http')),'Finalizer contract review scope or mutation checks failed')
    source=[]
    for folder in ('cloud-core/src','cloud-android/src','cloud-network/src','tools','bridge'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and p.suffix in ('.java','.kt','.py','.ps1','.cs','.csproj','.json') and not any(part in ('build','bin','obj','artifacts','__pycache__') for part in p.relative_to(ROOT/folder).parts):source.append(p)
    source += [ROOT/'build-cloud.ps1',ROOT/'build-host.ps1',ROOT/'cloud-core/build.ps1',ROOT/'evidence/review_final_apk.py']
    evidence=[
        'cloud-build.json','cloud-signature.txt','cloud-badging.txt','cloud-manifest.txt','cloud-d8.txt',
        'apk-final-independent-review.json','apk-final-independent-hooks.txt','python-tests-final.txt',
        'core-tests-jvm.txt','network-build-tests.txt','bridge-build-tests.txt','host-hook-and-lease-review.json','cloud3-full-build.txt',
        'acceptance-protection-audit/audit.json','acceptance-protection-audit/compile.txt','acceptance-protection-audit/run.txt',
        'cloud-runtime-review.json','cloud-paths-review.json','cloud-hooks-review.json','cloud-schedule-review-fixed.json',
        'queue-recovery-review/cloud3-ipc.json','queue-recovery-review/fixed.json','queue-recovery-review/before-fix.json',
        'queue-recovery-review/invalid-restore-before.txt','queue-recovery-review/invalid-restore-after.txt',
        'stale-pending-audit/audit.json','stale-pending-audit/before-regression.txt','stale-pending-audit/after-regression.txt',
        'network-eresult-audit/repair-validation.json','network-eresult-audit/index.json',
        'acceptance-host-audit.md','acceptance-host-audit-cloud1-cloud2-history.md','acceptance-core-audit.md','final-doc-review.md','FinalHookSelection.java',
        'refresh-cloud3-host-review.py','cloud3-final-independent-review-run.txt','build-record-python-tests.txt',
        'managed-patch/host-report.json','managed-patch/core-update-report.json',
        'core-tests-android-private.json','core-tests-android-private.txt','core-tests-android-private-cli.txt','android-core-publish-probe.json']
    paths=[ROOT/'evidence'/p for p in evidence]
    if qr_retested:paths.append(ROOT/'evidence/qr-screen-decode.txt')
    for folder in (UI_DIRECTORY,'evidence/cloud3-runtime-ipc','evidence/cloud3-navigation-theme','evidence/dex-hooks','evidence/cloud-download-review','evidence/cloud3-live-download-mismatch','evidence/cloud3-stale-context-note','evidence/cloud3-finalizer-schema-review','evidence/cloud3-update-source'):
        paths.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix not in ('.class','.pyc') and '__pycache__' not in p.parts)
    paths.extend([ROOT/'cloud-network/build/runtime-jars.json',ROOT/'cloud-network/build/test-results.json'])
    paths.extend([ROOT/'cloud-network/build/network.jar',ROOT/host['production_compile_jar']])
    paths.extend(ROOT/item['path'] for item in host['test_result_evidence'].values())
    paths.extend(ROOT/name for review in (download_review,stale_note) for name in review['evidence_sha256'])
    require(all(p.is_file() for p in paths),'Required delivery evidence missing')
    result={
        'status':'signed-phone-acceptance-test-build','date':'2026-11-28','timezone':'Asia/Shanghai',
        'artifact':str(apk),'artifact_sha256':digest,'bytes':apk.stat().st_size,'package':'com.sync.cinderbox',
        'original_apk':str(original),'original_apk_sha256':ORIGINAL_SHA,
        'version_name':VERSION_NAME,'version_code':VERSION_CODE,'certificate_sha256':CERT,
        'build_invocation':{**invocation,'arguments':[],'full_non_skip_build':True,'log':host['full_non_skip_build_log'],'log_sha256':host['full_non_skip_build_log_sha256']},
        'confirmed':{'signature':True,'static_review':True,'six_host_hooks':True,'androidx_cloud_fragment':True,'emulator_launcher_cloud_ui':True,'emulator_launcher_cloud_ui_qr':qr_retested,'emulator_three_themes_and_landscape':True,'displayed_qr_decoded':qr_retested,'emulator_periodic_job_registered':ui['periodic_job_registered']},
        'authenticated_session':{'observed':ui.get('authenticated_session_observed') is True,'preserved':ui.get('authenticated_session_preserved') is True,'real_account_authentication_retested':False},
        'qr_review':{'retested_for_final_apk':qr_retested,'not_retested_reason':ui.get('qr_not_retested_reason','') if qr_session_skip else ''},
        'local_tests':{'core':293,'save_validator':66,'directory_swap':10,'network':network['assertions'],'cloud_download':network['cloud_download_assertions'],'cloud_download_cases':network['cloud_download_cases'],'cloud_rpc':network['cloud_rpc_result_assertions'],'python':int(python_count.group(1)),'bridge':16,'ipc':ipc['ipc']['assertions'],'theme':theme['tests']['theme']['assertions'],'navigation':theme['tests']['navigation']['assertions'],'fragment_text_buttons':text_buttons['assertions'],'theme_ordinal_scalar_folds':ordinal['scalarFolds'],'theme_ordinal_ordering':ordinal['orderingAssertions'],'real_steam':False},
        'reported_live_download':{'status':download_review['live_user_case_status'],'user_confirmed_download_success':True,'candidate_apk_sha256':user_retest['candidate_apk_sha256'],'network_sha256':user_retest['network_sha256'],'agent_performed_download':False,'actual_download_body_captured':False,'root_cause_proven':False,'synthetic_cases_passed':67,'synthetic_assertions':573,'full_cloud_roundtrip_verified':False,'final_apk_retest':False},
        'android_isolated_core':{'assertions_completed':True,'process_exit_clean':False,'exit_code':139,'accepted':False},
        'not_accepted':['Steam authentication flow retest on the final APK and complete cloud roundtrip','download retest on the final APK; the user reported success only on the identified prior candidate with the unchanged network jar','real phone gameplay and SMAPI save events','complete on-device fault injection and persisted job execution after reboot','real ARM64 and 16KB page compatibility']+(['QR flow retest on the final APK; existing authenticated user session was preserved'] if qr_session_skip else []),
        'retired_version':'cloud.1 withdrawn; retained only under evidence/retired-builds; do not use with real saves',
        'known_game_blocker':'MuMu MonoMod.Core libc::__errno_location resolution failure; not proved emulator-only',
        'source_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(source))},
        'document_sha256':{str(p):sha(p) for p in [ROOT/'README.md',ROOT.parent/'融合说明.md',ROOT.parent/'验证记录.md']},
        'evidence_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(paths))}}
    metadata.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (ROOT/'dist/STATUS.txt').write_text(VERSION_NAME+' 已完整构建、签名和静态/界面复核；存档作为第四个 AndroidX 页面集成。下载包装兼容离线 67 场景通过，用户已回报同网络 JAR 前候选下载成功；最终包下载、完整云往返、手机游戏及设备故障测试待验。cloud.1 已撤回，请勿使用旧包。\n',encoding='utf-8')
    print(json.dumps({'written':str(metadata),'artifact_sha256':digest,'bytes':apk.stat().st_size},indent=2))

if __name__=='__main__':main()
