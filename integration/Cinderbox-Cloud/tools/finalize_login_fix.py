"""Bind the cloud.4 login fix to current tests and APK, retaining cloud.3 history.

This local release check needs the recorded review artifacts. It does not build,
publish, authenticate, or claim a real Steam login/cloud round trip.
"""
from __future__ import annotations
import argparse,hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/'evidence/releases/cloud.3-published'
OUTPUT=ROOT/'dist/DELIVERY-METADATA.json'
VERSION='0.8.1-cloud.4';CODE=113004
CERT='f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611'
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8-sig'))
def require(value,message):
    if not value:raise ValueError(message)
def hashes(values):
    for name,digest in values.items():
        path=Path(name) if Path(name).is_absolute() else ROOT/name
        require(path.is_file() and sha(path)==digest,'Changed input: '+name)
def record(paths):return {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):sha(p) for p in sorted(set(paths))}
def finalize():
    baseline=json.loads((ARCHIVE/'ARCHIVE.json').read_text(encoding='utf8'))
    for item in baseline['files']:require(sha(ARCHIVE/item['path'])==item['sha256'],'Published cloud.3 archive changed: '+item['path'])
    build=read('evidence/cloud-build.json');apk=Path(build['artifact']);digest=sha(apk)
    require(digest==build['artifact_sha256'] and apk.stat().st_size==build['bytes'],'APK/build mismatch')
    require(build['signature_verified'] and build['zip_alignment_verified'],'APK verification failed')
    require(build['build_invocation']=={'script':'build-cloud.ps1','skip_network':False,'skip_bridge':False},'Requires complete non-skip build')
    require(read('evidence/cloud4-full-build.txt')['artifact_sha256']==digest,'Full build log mismatch')
    require((ROOT/'dist/SHA256SUMS-cloud.txt').read_text(encoding='utf8').split()[0]==digest,'Checksum mismatch')
    badging=(ROOT/'evidence/cloud-badging.txt').read_text(encoding='utf8')
    require(f"versionCode='{CODE}'" in badging and f"versionName='{VERSION}'" in badging,'Wrong package version')
    require(CERT in (ROOT/'evidence/cloud-signature.txt').read_text(encoding='utf8').lower(),'Stable signing certificate changed')
    compiled=build['production_compile'];hashes(compiled['source_sha256'])
    require(compiled['passed'] and sha(ROOT/compiled['jar'])==compiled['jar_sha256'],'Production Java compile binding mismatch')
    network=read('cloud-network/build/test-results.json');runtime=read('cloud-network/build/runtime-jars.json')
    require(network['ok'] and network['assertions']==3531 and not network['real_steam'] and not network['android_device'],'Network suite incomplete')
    require(network['network_sha256']==runtime['network_sha256']==compiled['network_jar_sha256']==sha(ROOT/'cloud-network/build/network.jar'),'Network jar/test/build mismatch')
    for item in runtime['artifacts']:require(sha(item['path'])==item['sha256'],'Runtime dependency changed')
    require('RESULT: 16 tests passed; 0 platform capability skips.' in (ROOT/'evidence/bridge-build-tests.txt').read_text(encoding='utf8'),'Bridge suite failed')
    core=(ROOT/'evidence/core-tests-jvm.txt').read_text(encoding='utf8')
    for marker in ('PASS: 293 assertions;','PASS SaveValidator: 66 assertions;','PASS: 10 directory-swap assertions;'):require(marker in core,'Core suite incomplete')
    python=(ROOT/'evidence/python-tests-cloud4.txt').read_text(encoding='utf8')
    require('Ran 39 tests' in python and re.search(r'^OK\s*$',python,re.M) and 'FAILED' not in python,'Python suite incomplete')
    audit=read('evidence/apk-final-independent-review.json')
    require(audit['ok'] and not audit['errors'] and len(audit['checks'])==10 and audit['checks'][0]['details']['sha256']==digest,'Final APK review mismatch')
    for name,value in audit['review_source_sha256'].items():require(sha(ROOT/'evidence'/name)==value,'APK reviewer changed')
    runner=ROOT/'tools/review-harnesses/run_login_reentry_review.py'
    current=read('build/review-harnesses/login-reentry/current/result.json');old=read('build/review-harnesses/login-reentry/cloud3-baseline/result.json')
    require(current['ok'] and current['assertions']==61 and len(current['cases'])==15 and all(c['ok'] for c in current['cases']),'Actual facade login regressions failed')
    require(current['compile_exit_code']==current['run_exit_code']==0 and old['compile_exit_code']==0 and old['run_exit_code']==1 and not old['ok'],'Before/after result incomplete')
    require(current['runner_sha256']==old['runner_sha256']==sha(runner),'Before/after runner differs')
    fixtures=lambda r:{Path(i['path']).name:i['sha256'] for i in r['fixtures']}
    require(fixtures(current)==fixtures(old),'Before/after fixtures differ')
    for result in (current,old):
        require(result['actual_facade_source'] and result['real_coroutines']=='1.10.2' and not any(result[k] for k in ('real_steam','real_network','android_device')),'Facade test scope changed')
        for item in result['source']+result['fixtures']+result['compiler']:require(sha(item['path'])==item['sha256'],'Facade test input changed')
    require(Path(old['source'][0]['path']).resolve().is_relative_to(ARCHIVE),'Baseline is not published cloud.3 archive')
    old_busy=[c['name'] for c in old['cases'] if not c['ok'] and 'A cloud operation is already in progress' in c.get('message','')]
    require(len(old_busy)==5,'Expected old busy failures not reproduced')
    for name in ('runtime','ipc','schedule','queue'):
        result=read('evidence/cloud4-runtime-regression/'+name+'/result.json');require(result['passed'],'Host regression failed: '+name)
        if 'source_sha256' in result:hashes(result['source_sha256'])
        if 'production' in result:
            for source,value in result['production'].items():require(sha(ROOT/'cloud-android/src/com/sync/cinderbox/cloud'/source)==value,'IPC production source changed')
    require(read('evidence/cloud4-runtime-regression/ipc/result.json')['harness_sha256']==sha(ROOT/'tools/review-harnesses/run_ipc_review.py'),'IPC runner changed')
    ui=read('evidence/cloud-ui-cloud.4-final/login-result.json');basic=read('evidence/cloud-ui-cloud.4-final/basic-result.json')
    require(ui['ok'] and ui['apk_sha256']==basic['apk_sha256']==digest,'UI artifact mismatch')
    require(ui['authenticated_session_observed'] and ui['authenticated_session_preserved'] and ui['four_tab_navigation_preserved'] and len(ui['login_reopen_checks'])==3 and not ui['cloud_fatal'],'Saved-session UI checks failed')
    require(not any(ui[k] for k in ('session_logout_or_clear','real_steam_login','explicit_cloud_write_initiated','game_entered')),'UI scope changed')
    require(ui['script_sha256']==sha(ROOT/'evidence/cloud4-ui-review.py'),'UI runner changed')
    require(not basic['companion_installed'] and basic['original_installed'] and ui['main_pid']!=ui['cloud_pid'],'Single-app/process coexistence failed')
    sources=[]
    for folder in ('cloud-core','cloud-network','cloud-android','bridge','tools'):
        sources.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.java','.kt','.py','.ps1','.cs','.csproj','.json','.md','.txt','.Companion') and not set(p.relative_to(ROOT).parts)&{'build','bin','obj','artifacts','__pycache__'})
    sources.extend(ROOT/name for name in ('build-cloud.ps1','build-host.ps1'))
    evidence=[ROOT/'evidence'/name for name in ('cloud-build.json','cloud-signature.txt','cloud-badging.txt','cloud-manifest.txt','cloud-d8.txt','cloud4-full-build.txt','cloud4-full-build-stderr.txt','python-tests-cloud4.txt','core-tests-jvm.txt','network-build-tests.txt','bridge-build-tests.txt','apk-final-independent-review.json','apk-final-independent-signature.txt','apk-final-independent-hooks.txt','cloud4-final-independent-review-run.txt','review_final_apk.py','FinalHookSelection.java','cloud4-ui-review.py','cloud4-ui-review-run.txt','cloud4-device-basic.txt')]
    for folder in ('evidence/cloud-ui-cloud.4-final','evidence/cloud4-runtime-regression','build/review-harnesses/login-reentry/current','build/review-harnesses/login-reentry/cloud3-baseline'):
        evidence.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix not in ('.class','.pyc'))
    evidence.extend([ROOT/'cloud-network/build/network.jar',ROOT/'cloud-network/build/runtime-jars.json',ROOT/'cloud-network/build/test-results.json',ROOT/compiled['jar'],ARCHIVE/'ARCHIVE.json'])
    docs=[ROOT/'README.md'];pub=ROOT.parent/'Cinderbox-Publish'
    docs.extend(pub/name for name in ('README.md','integration/Cinderbox-Cloud/README.md','integration/Cinderbox-Cloud/BUILDING.md','integration/Cinderbox-Cloud/VALIDATION.md') if (pub/name).is_file())
    result={'schema_version':2,'scope':'cloud.4 login reentry fix; current regression and APK binding, not a replay of historical cloud.3 acceptance gates','version_name':VERSION,'version_code':CODE,'artifact':str(apk),'artifact_sha256':digest,'bytes':apk.stat().st_size,'certificate_sha256':CERT,'baseline_release':'v0.8.1-cloud.3','baseline_archive_files_verified':len(baseline['files']),'verification':{'python_tests':39,'network_assertions':3531,'bridge_tests':16,'core_assertions':369,'login_cases':15,'login_assertions':61,'old_busy_reproductions':old_busy,'apk_static_checks':10,'existing_session_login_page_reopens':3},'source_sha256':record(sources),'document_sha256':record(docs),'evidence_sha256':record(evidence),'limitations':['QR/password/Guard real authentication not retested: existing user session preserved','No new real Steam upload/download/conflict/restore round trip','Phone gameplay, SMAPI save events, original Saves isolation, physical ARM64 and 16KB device behavior remain unverified','Synthetic timeout checks do not wait the full production five-minute deadline']}
    OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8');return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--verify',action='store_true');args=parser.parse_args()
    result=json.loads(OUTPUT.read_text(encoding='utf8')) if args.verify else finalize()
    require(sha(result['artifact'])==result['artifact_sha256'],'Delivered APK changed');count=0
    for key in ('source_sha256','document_sha256','evidence_sha256'):hashes(result[key]);count+=len(result[key])
    print(json.dumps({'ok':True,'version_name':result['version_name'],'artifact_sha256':result['artifact_sha256'],'checked_files':count,'real_steam_login_retested':False,'phone_verified':False},indent=2))
if __name__=='__main__':main()
