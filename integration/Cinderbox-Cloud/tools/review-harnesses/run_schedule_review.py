"""Compile actual CloudRuntime with isolated fake Android scheduling/persistence."""
from pathlib import Path
import argparse, ast, hashlib, json, subprocess

ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir())
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--phase',choices=['baseline','fixed'],default='fixed')
parser.add_argument('--output',type=Path,help='Write this run result JSON to a separate evidence path.')
args=parser.parse_args()
BASE=ROOT/'build/review-harnesses/schedule';SRC=BASE/'src';OUT=BASE/'classes'
tree=ast.parse((ROOT/'tools/review-harnesses/run_runtime_review.py').read_text(encoding='utf-8'))
assignment=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='files' for t in n.targets))
files=ast.literal_eval(assignment.value)
files.pop('com/sync/cinderbox/cloud/RuntimeReviewTest.java')
files.update({
'android/content/Context.java':r'''package android.content;
import java.util.*;import android.app.job.*;
public class Context {
 public static final String CONNECTIVITY_SERVICE="connectivity",JOB_SCHEDULER_SERVICE="jobs";
 public static final class Disk {public final Map<String,Map<String,Object>> values=new HashMap<>();public int commits,failCommit=-1;public boolean unreadable;}
 public final Disk disk;private final Map<String,SharedPreferences> preferences=new HashMap<>();
 public final JobScheduler scheduler=new JobScheduler();public boolean missingScheduler;
 public final android.net.ConnectivityManager cm=new android.net.ConnectivityManager();
 public Context(){this(new Disk());}public Context(Disk d){disk=d;}
 public Context getApplicationContext(){return this;}
 public SharedPreferences getSharedPreferences(String n,int mode){if(disk.unreadable)throw new IllegalStateException("private-secret-must-not-be-displayed");return preferences.computeIfAbsent(n,k->new SharedPreferences(disk,k));}
 public Object getSystemService(String n){return CONNECTIVITY_SERVICE.equals(n)?cm:missingScheduler?null:scheduler;}
}''',
'android/content/SharedPreferences.java':r'''package android.content;
import java.util.*;
public class SharedPreferences {
 private final Context.Disk disk;private final String name;public final Map<String,Object> map;
 public SharedPreferences(Context.Disk d,String n){disk=d;name=n;map=new HashMap<>(d.values.getOrDefault(n,Collections.emptyMap()));}
 public String getString(String k,String d){return (String)map.getOrDefault(k,d);}public long getLong(String k,long d){return ((Number)map.getOrDefault(k,d)).longValue();}public boolean getBoolean(String k,boolean d){return (Boolean)map.getOrDefault(k,d);}
 public Editor edit(){return new Editor();}
 public class Editor {private final Map<String,Object> staged=new HashMap<>();public Editor putString(String k,String v){staged.put(k,v);return this;}public Editor putLong(String k,long v){staged.put(k,v);return this;}public Editor putBoolean(String k,boolean v){staged.put(k,v);return this;}
 public boolean commit(){map.putAll(staged);if(++disk.commits==disk.failCommit)return false;disk.values.put(name,new HashMap<>(map));return true;}}
}''',
'android/app/job/JobInfo.java':r'''package android.app.job;
import android.content.ComponentName;
public class JobInfo {
 public static final int NETWORK_TYPE_ANY=1,BACKOFF_POLICY_EXPONENTIAL=1;
 public int id,network,policy;public long interval,latency,backoff;public boolean persisted;
 public static class Builder {private final JobInfo info=new JobInfo();public Builder(int id,ComponentName c){info.id=id;}
 public Builder setRequiredNetworkType(int n){info.network=n;return this;}public Builder setPersisted(boolean b){info.persisted=b;return this;}public Builder setBackoffCriteria(long n,int p){info.backoff=n;info.policy=p;return this;}public Builder setPeriodic(long n){info.interval=n;return this;}public Builder setMinimumLatency(long n){info.latency=n;return this;}public JobInfo build(){return info;}}
}''',
'android/app/job/JobScheduler.java':r'''package android.app.job;
import java.util.*;
public class JobScheduler {
 public static final int RESULT_SUCCESS=1,RESULT_FAILURE=0;
 public int result=RESULT_SUCCESS,calls;public RuntimeException failure;
 public final Map<Integer,Integer> results=new HashMap<>();public final Map<Integer,JobInfo> pending=new HashMap<>();
 public int schedule(JobInfo info){calls++;if(failure!=null)throw failure;int r=results.getOrDefault(info.id,result);if(r==RESULT_SUCCESS)pending.put(info.id,info);return r;}
}''',
'com/sync/cinderbox/cloud/ScheduleReviewTest.java':r'''package com.sync.cinderbox.cloud;
import android.content.*;import android.app.job.*;import android.os.Bundle;import java.lang.reflect.*;import java.nio.file.*;import java.util.*;
public final class ScheduleReviewTest {
 static int assertions,cases;static final List<String> failures=new ArrayList<>();
 interface Test {void run()throws Exception;}
 static void check(boolean value,String detail){assertions++;if(!value)throw new AssertionError(detail);}
 static void test(String name,Test action){cases++;resetMemory();try{action.run();System.out.println("PASS "+name);}catch(Throwable e){failures.add(name+": "+e);System.out.println("FAIL "+name+": "+e);}}
 static void resetMemory(){try{Field f=CloudRuntime.class.getDeclaredField("scheduleWarnings");f.setAccessible(true);((Map<?,?>)f.get(null)).clear();}catch(ReflectiveOperationException ignored){}}
 static Object schedule(Context c,boolean p)throws Exception{Method m=CloudRuntime.class.getDeclaredMethod("schedule",Context.class,boolean.class);m.setAccessible(true);try{return m.invoke(null,c,p);}catch(InvocationTargetException e){throw (Exception)e.getCause();}}
 static String status(Context c)throws Exception{try{Method m=CloudRuntime.class.getDeclaredMethod("schedulerStatus",Context.class);m.setAccessible(true);return (String)m.invoke(null,c);}catch(NoSuchMethodException absent){return "";}}
 static String restarted(Context c)throws Exception{resetMemory();return status(new Context(c.disk));}
 public static void main(String[] ignored)throws Exception{
  test("RESULT_FAILURE is persistently visible",()->{Context c=new Context();c.scheduler.result=0;schedule(c,false);String s=restarted(c);check(s.contains("未获系统接受"),"failure return code disappeared: "+s);check(!s.contains("已获系统接受"),"failure incorrectly says accepted");});
  test("exception is persistently visible and sanitized",()->{Context c=new Context();c.scheduler.failure=new IllegalStateException("private-secret-must-not-be-displayed");schedule(c,true);String s=restarted(c);check(s.contains("IllegalStateException"),"exception type disappeared: "+s);check(!s.contains("private-secret"),"exception text leaked");});
  test("missing scheduler remains visible",()->{Context c=new Context();c.missingScheduler=true;schedule(c,false);check(restarted(c).contains("不可用"),"null service silently swallowed");});
  test("acceptance states only the last accepted request",()->{Context c=new Context();Object accepted=schedule(c,false);String s=restarted(c);check(Boolean.TRUE.equals(accepted),"confirmed acceptance not returned");check(s.contains("上次请求已获系统接受")&&s.contains("不代表已执行"),"historical acceptance wording missing: "+s);JobInfo j=c.scheduler.pending.get(47012);check(j!=null&&j.network==1&&j.persisted&&j.latency==1500&&j.backoff==30000&&j.policy==1,"one-shot constraints changed");});
  test("periodic failure is not hidden by one-shot acceptance",()->{Context c=new Context();c.scheduler.results.put(47011,0);schedule(c,true);schedule(c,false);String s=restarted(c);check(s.contains("定期重试：未获系统接受")&&s.contains("事件重试：上次请求已获系统接受"),"job outcomes overwritten: "+s);});
  test("write-ahead persistence failure never claims registration",()->{Context c=new Context();c.disk.failCommit=1;Object accepted=schedule(c,false);check(!Boolean.TRUE.equals(accepted),"unrecorded request claimed success");check(c.scheduler.calls==0,"OS called without durable pending marker");check(status(c).contains("无法持久记录"),"persistence failure invisible");});
  test("outcome persistence failure leaves pending confirmation",()->{Context c=new Context();c.disk.failCommit=2;Object accepted=schedule(c,false);check(!Boolean.TRUE.equals(accepted),"unrecorded outcome claimed confirmation");check(c.scheduler.calls==1,"OS request absent");check(status(c).contains("无法持久记录"),"outcome write failure invisible");check(restarted(c).contains("结果待确认"),"restart lost durable pending marker");});
  test("retry recovers safely using only fixed IDs",()->{Context c=new Context();c.scheduler.result=0;schedule(c,true);schedule(c,false);c.scheduler.result=1;check(Boolean.TRUE.equals(schedule(c,true))&&Boolean.TRUE.equals(schedule(c,false)),"retry not accepted");for(int n=0;n<3;n++){schedule(c,true);schedule(c,false);}check(c.scheduler.pending.keySet().equals(new HashSet<>(Arrays.asList(47011,47012))),"retry creates extra jobs");JobInfo periodic=c.scheduler.pending.get(47011);check(periodic.interval==900000&&periodic.persisted&&periodic.network==1,"periodic constraints changed");check(!restarted(c).contains("未获系统接受"),"success did not replace stale failure");});
  test("unknown state is not presented as registered",()->{String s=status(new Context());check(s.contains("尚未请求"),"unknown status is not explicit: "+s);});
  test("unreadable state is visible without leaking contents",()->{Context c=new Context();c.disk.unreadable=true;String s=status(c);check(s.contains("无法读取"),"state read failed silently");check(!s.contains("private-secret"),"state exception leaked");});
  test("manual retry operation returns failure rather than success",()->{CloudPaths.root=Files.createTempDirectory("schedule-review-").toFile();Context c=new Context();c.scheduler.result=0;Constructor<CloudRuntime> ctor=CloudRuntime.class.getDeclaredConstructor(Context.class);ctor.setAccessible(true);CloudRuntime runtime=ctor.newInstance(c);Method execute=CloudRuntime.class.getDeclaredMethod("execute",String.class,Bundle.class);execute.setAccessible(true);Bundle out;try{out=(Bundle)execute.invoke(runtime,"scheduleRetry",new Bundle());}catch(InvocationTargetException e){throw (Exception)e.getCause();}check("ERROR".equals(out.getString("status")),"manual failed registration reported success");check(runtime.status().getString("scheduler","").contains("未获系统接受"),"status Bundle omits scheduling failure");});
  System.out.println("RESULT: "+cases+" cases; "+assertions+" assertions; "+failures.size()+" failures; simulated Android/jobs/persistence only");
  if(!failures.isEmpty())throw new AssertionError(String.join("\n",failures));
 }
}''',
})
for name,source in files.items():
    target=SRC/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(source,encoding='utf-8')
OUT.mkdir(parents=True,exist_ok=True)
jdk=ROOT.parent/'.tools/jdk-17.0.21.1+2/bin'
production=[ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java',ROOT/'cloud-android/src/com/sync/cinderbox/cloud/SnapshotQueueGate.java']
sources=list(SRC.rglob('*.java'))+list((ROOT/'cloud-core/src/main/java').rglob('*.java'))+production
compiled=subprocess.run([str(jdk/'javac.exe'),'--release','11','-encoding','UTF-8','-d',str(OUT),*[str(p) for p in sources]],text=True,encoding='utf-8',errors='replace',capture_output=True)
result=None
if compiled.returncode==0:
    result=subprocess.run([str(jdk/'java.exe'),'-Dfile.encoding=UTF-8','-cp',str(OUT),'com.sync.cinderbox.cloud.ScheduleReviewTest'],text=True,encoding='utf-8',errors='replace',capture_output=True)
report={'phase':args.phase,'compiled':compiled.returncode==0,'passed':result is not None and result.returncode==0,'compile_stdout':compiled.stdout,'compile_stderr':compiled.stderr,'stdout':result.stdout if result else '', 'stderr':result.stderr if result else '', 'scope':'Actual CloudRuntime and core; fake Android JobScheduler, Context, SharedPreferences and SQLite; modeled restart is not Android process/reboot evidence','real_account_used':False,'device_used':False,'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in production+[Path(__file__).resolve(),Path(__file__).with_name('run_runtime_review.py')]}}
path=args.output or ROOT/f'evidence/cloud-schedule-review-{args.phase}.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(compiled.stdout+compiled.stderr+report['stdout']+report['stderr']);print('Evidence:',path)
raise SystemExit(0 if report['passed'] else 1)
