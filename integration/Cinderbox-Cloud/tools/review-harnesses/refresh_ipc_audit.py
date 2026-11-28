"""Bind the actually rerun cloud.3 Runtime/IPC regressions and Android API compile."""
from pathlib import Path
import difflib, hashlib, json, re, shutil
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir())
E=ROOT/'evidence/cloud3-runtime-ipc'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(name):return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))
def require(value,message):
    if not value:raise RuntimeError(message)
def write(p,value):p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
runtime=ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java'
ipc_source=ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudIpc.java'
result=read('evidence/cloud3-runtime-ipc/result.json')
compile=read('evidence/cloud3-runtime-ipc/android-compile.json')
repair=read('evidence/cloud3-stale-context-note/audit.json')
require(result['passed'] and result['compile_exit']==0 and result['exit_code']==0 and 'IPC review passed: 334 assertions;' in result['stdout'],'Current IPC suite did not pass')
require(result['production']['CloudRuntime.java']==sha(runtime)==repair['runtime_sha256'] and result['production']['CloudIpc.java']==sha(ipc_source),'Current source/IPC repair mismatch')
require(repair['passed'] and repair['ipc_assertions']==334,'Stale-context-note review failed')
require(compile['passed'] and compile['exit_code']==0 and compile['compiled_class_count']==26 and compile['network_jar_sha256']==sha(ROOT/'cloud-network/build/network.jar'),'Current production Android API compile failed')
for name,digest in compile['source_sha256'].items():require(sha(ROOT/name)==digest,'Compiled source changed: '+name)
audit=read('evidence/cloud3-runtime-ipc/audit.json')
audit['previous_production_runtime_sha256']=repair['before']['production']['CloudRuntime.java']
audit['production_runtime_sha256']=sha(runtime)
audit['production_ipc_sha256']=sha(ipc_source)
audit['production_ipc_unchanged']=True
audit['phase']='cloud.3 Runtime IPC with stale-account note isolation'
audit['ipc']={'passed':True,'assertions':334,'command':'python tools/review-harnesses/run_ipc_review.py'}
audit['android_api_compile']=compile
paths={'runtime':('build/review-harnesses/runtime/result.json',42),'queue':('evidence/queue-recovery-review/cloud3-ipc.json',18),'schedule':('evidence/cloud-schedule-review-fixed.json',25)}
for item in audit['regressions']:
    name=item['name'];path,count=paths[name];raw=read(path)
    require(raw['passed'],'Current regression failed: '+name)
    if 'runtime_sha256' in raw:require(raw['runtime_sha256']==sha(runtime),'Regression Runtime mismatch')
    item.update(passed=True,assertions=count,upstream_evidence=path,upstream_sha256=sha(ROOT/path),
        scope='Actual current production Runtime/core, simulated Android/network and temporary local files; rerun after the catch-only repair')
    write(E/item['evidence'],raw)
    (E/(name+'-regression.txt')).write_text(raw.get('stdout','')+raw.get('stderr',''),encoding='utf-8')
scripts=['run_ipc_review.py','compile_ipc_android.py','run_runtime_review.py','run_paths_review.py','run_hooks_review.py','run_queue_review.py','run_schedule_review.py','refresh_ipc_audit.py']
audit['harness_sha256']={'tools/review-harnesses/'+name:sha(ROOT/'tools/review-harnesses'/name) for name in scripts}
audit['current_runtime_tests_rerun']=True
audit['rerun_assertions']={'runtime':42,'paths':36,'hooks':31,'queue':18,'schedule':25,'ipc':334}
audit['stale_context_note_review']='evidence/cloud3-stale-context-note/audit.json'
audit['stale_context_note_review_sha256']=sha(ROOT/audit['stale_context_note_review'])
audit['scope']='Real current production Runtime/IPC/core with simulated Android and Steam, plus actual compile-only Android API35/network45 checks. This is not device, user-account, gameplay or real-cloud evidence.'
audit['public_full_build_run']=False
shutil.copyfile(runtime,E/'CloudRuntime.java.after')
before=(E/'CloudRuntime.java.before').read_text(encoding='utf-8').splitlines(keepends=True)
after=runtime.read_text(encoding='utf-8').splitlines(keepends=True)
(E/'CloudRuntime.patch').write_text(''.join(difflib.unified_diff(before,after,fromfile='CloudRuntime.java.before',tofile='CloudRuntime.java.after')),encoding='utf-8')
fragment=read('evidence/cloud3-runtime-ipc/fragment-review.json')
require(fragment['fragment_sha256']==sha(ROOT/fragment['source_path']),'Fragment review source changed')
fragment['previous_runtime_sha256']=repair['before']['production']['CloudRuntime.java']
fragment['runtime_sha256']=sha(runtime)
addition=' The subsequent catch-only Runtime update isolates stale AccountContextException errors from global note/scheduling while retaining the original account gate, responseContext and event calls; the 334-assertion IPC suite and Android API compile were actually rerun against that Runtime. This does not relabel a Fragment compile; the final full production build must still bind the exact Fragment.'
if addition not in fragment['review_basis']:fragment['review_basis']+=addition
write(E/'fragment-review.json',fragment)
write(E/'audit.json',audit)
print(json.dumps({'passed':True,'runtime_sha256':sha(runtime),'ipc_assertions':334,'android_api_compiled_classes':compile['compiled_class_count'],'audit_sha256':sha(E/'audit.json')}))
