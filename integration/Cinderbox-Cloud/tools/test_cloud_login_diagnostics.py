"""Exercise actual bounded login diagnostics and Service; fake Android, no user data.

JVM restart cases reset only helper statics to model another process. They do not
claim Android process-death durability. A separate API 35 compile checks real APIs.
"""
from pathlib import Path
import ast
import hashlib
import json
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROD = ROOT / 'cloud-android/src/com/sync/cinderbox/cloud'
BUILD = ROOT / 'build/cloud8-login-diagnostics'
JDK = ROOT.parent / '.tools/jdk-17.0.21.1+2/bin'
ANDROID = ROOT.parent / '.tools/android-sdk/platforms/android-35/android.jar'

SHARED_PREFERENCES = r'''package android.content;import java.util.*;
public class SharedPreferences {
 public final Map<String,String> map=new HashMap<>();public boolean denyRead,denyCommit,failCommit;public int commits;
 public String getString(String k,String fallback){if(denyRead)throw new SecurityException("synthetic private storage read denied");return map.getOrDefault(k,fallback);}
 public Editor edit(){return new Editor();}
 public class Editor {final Map<String,String> pending=new HashMap<>();public Editor putString(String k,String v){pending.put(k,v);return this;}
 public void apply(){commits++;if(denyCommit)throw new SecurityException("synthetic private storage write denied");map.putAll(pending);}}
}'''

DIAGNOSTICS_TEST = r'''package com.sync.cinderbox.cloud;
import android.content.*;import android.os.*;import java.lang.reflect.*;import java.util.*;
public final class LoginDiagnosticsTest {
 static int checks,cases;static void v(boolean b,String m){checks++;if(!b)throw new AssertionError(m);}static void eq(Object a,Object b,String m){v(Objects.equals(a,b),m+" actual="+a+" expected="+b);}
 interface Action {void run()throws Exception;}static void test(String n,Action a)throws Exception{reset();a.run();cases++;System.out.println("PASS "+n);}
 static SharedPreferences prefs(Context c){return c.getSharedPreferences("cloud-login-diagnostics",Context.MODE_PRIVATE);}
 static String stored(Context c){return prefs(c).getString("history","");}static long occurrences(String s,String part){return Arrays.stream(s.split("\\n")).filter(x->x.endsWith("|"+part)).count();}
 static void reset()throws Exception{for(String n:new String[]{"loaded","processStarted","foreground","wakeLock"}){Field f=CloudLoginDiagnostics.class.getDeclaredField(n);f.setAccessible(true);f.setBoolean(null,false);}Field available=CloudLoginDiagnostics.class.getDeclaredField("storageAvailable");available.setAccessible(true);available.setBoolean(null,true);Field entries=CloudLoginDiagnostics.class.getDeclaredField("entries");entries.setAccessible(true);((Deque<?>)entries.get(null)).clear();Field checked=CloudLoginDiagnostics.class.getDeclaredField("protectionCheckedAt");checked.setAccessible(true);checked.setLong(null,-1);Handler.now=0;}
 public static void main(String[] args)throws Exception{
  test("one_start_marker_per_process_and_private_preferences",()->{Context c=new Context();Handler.now=1234;CloudLoginDiagnostics.started(c);CloudLoginDiagnostics.started(c);String a=CloudLoginDiagnostics.report(c);eq(occurrences(stored(c),"PROCESS_STARTED"),1L,"one marker");eq(prefs(c).commits,1,"readback never rewrites");eq(c.preferences.size(),1,"one private diagnostics file");v(a.contains("当前云进程：789"),"current PID included");v(a.contains("本次云进程启动"),"process boundary visible");v(a.contains("1.2 秒"),"elapsed only");v(a.contains("尚未检查"),"unknown resources are not reported as inactive");});
  test("unknown_and_sensitive_text_is_rejected",()->{Context c=new Context();CloudLoginDiagnostics.started(c);String baseline=stored(c);for(String s:new String[]{null,"","AUTH_ERROR\npassword=synthetic-secret","https://private.invalid/token","76561198000000001","C:/private/save","alice","AUTH_ERROR|secret"})CloudLoginDiagnostics.record(c,s);eq(stored(c),baseline,"unknown values never persisted");String a=CloudLoginDiagnostics.report(c);for(String s:new String[]{"synthetic-secret","private.invalid","76561198000000001","C:/private/save","alice"})v(!a.contains(s),"unknown text excluded");});
  test("fixed_event_labels_deduplicate_without_losing_transitions",()->{Context c=new Context();CloudLoginDiagnostics.record(c,"AUTH_CONNECTING");CloudLoginDiagnostics.record(c,"AUTH_CONNECTING");CloudLoginDiagnostics.record(c,"AUTH_WAITING_GUARD");CloudLoginDiagnostics.record(c,"AUTH_ERROR");CloudLoginDiagnostics.record(c,"AUTH_ERROR");eq(stored(c).split("\\n").length,4,"only consecutive duplicate codes removed");v(CloudLoginDiagnostics.report(c).contains("等待 Steam 确认或验证码 [AUTH_WAITING_GUARD]"),"human readable fixed phase");eq(occurrences(stored(c),"AUTH_ERROR"),1L,"onState and onError collapse");});
  test("history_is_bounded_at_32_and_newest_preserved",()->{Context c=new Context();for(int i=0;i<80;i++){Handler.now=i*1000;CloudLoginDiagnostics.record(c,i%2==0?"AUTH_CONNECTING":"AUTH_ERROR");}String log=stored(c);eq(log.split("\\n").length,32,"storage bounded");v(log.startsWith("48000|"),"oldest records discarded");v(log.endsWith("79000|AUTH_ERROR\n"),"newest retained");v(log.length()<2048,"bounded payload");});
  test("modeled_process_restart_retains_previous_tail_and_resets_resources",()->{Context c=new Context();Handler.now=300;CloudLoginDiagnostics.record(c,"AUTH_WAITING_GUARD");CloudLoginDiagnostics.setProtection(true,true);reset();Handler.now=900;CloudLoginDiagnostics.started(c);String a=CloudLoginDiagnostics.report(c);eq(occurrences(stored(c),"PROCESS_STARTED"),2L,"new boundary persisted");v(a.contains("较早云进程启动")&&a.contains("本次云进程启动"),"both starts distinguished");v(a.contains("AUTH_WAITING_GUARD"),"previous tail retained");v(a.contains("尚未检查"),"stale FGS and lock not restored");v(!a.contains("登录通知服务：运行中"),"previous foreground state never persisted");});
  test("resource_state_reflects_latest_service_check",()->{Context c=new Context();Handler.now=1000;CloudLoginDiagnostics.setProtection(true,true);Handler.now=1500;String a=CloudLoginDiagnostics.report(c);v(a.contains("登录通知服务：运行中")&&a.contains("CPU 保活：已持有"),"active resources");v(a.contains("500 毫秒前"),"sample age visible");CloudLoginDiagnostics.setProtection(false,false);String b=CloudLoginDiagnostics.report(c);v(b.contains("登录通知服务：未运行")&&b.contains("CPU 保活：未持有"),"release reflected");v(!stored(c).contains("true")&&!stored(c).contains("false"),"live resource booleans never persisted");});
  test("corrupt_or_injected_history_is_not_echoed_or_republished",()->{Context c=new Context();prefs(c).map.put("history","123|AUTH_CONNECTING\n-1|AUTH_ERROR\n9999999999999999999|AUTH_ERROR\n12|password=synthetic-secret\n13|AUTH_ERROR|synthetic-secret\nnot-a-time|AUTH_IDLE\n14|AUTH_LOGGED_IN\n");CloudLoginDiagnostics.started(c);String log=stored(c),report=CloudLoginDiagnostics.report(c);v(log.contains("123|AUTH_CONNECTING")&&log.contains("14|AUTH_LOGGED_IN"),"valid codes retained");v(!log.contains("synthetic-secret")&&!report.contains("synthetic-secret"),"injected content removed");v(!log.contains("-1|")&&!log.contains("9999999999999999999"),"invalid time discarded");eq(log.split("\\n").length,3,"only valid history and current start");});
  test("oversized_history_is_clipped_before_parsing",()->{Context c=new Context();StringBuilder b=new StringBuilder();for(int i=0;i<20000;i++)b.append('x');b.append("\n7|AUTH_WAITING_QR\n");prefs(c).map.put("history",b.toString());String a=CloudLoginDiagnostics.report(c);v(a.contains("AUTH_WAITING_QR"),"valid recent tail preserved");v(!a.contains("xxxx"),"oversized arbitrary data omitted");v(stored(c).length()<2048,"history reserialized with fixed codes");});
  test("unavailable_storage_and_failed_apply_do_not_break_login",()->{Context c=new Context();c.denyPreferences=true;CloudLoginDiagnostics.record(c,"AUTH_CONNECTING");v(CloudLoginDiagnostics.report(c).contains("部分记录暂时无法保存"),"storage exception explicit");v(CloudLoginDiagnostics.report(c).contains("AUTH_CONNECTING"),"memory history available");reset();c=new Context();prefs(c).denyCommit=true;CloudLoginDiagnostics.record(c,"AUTH_ERROR");v(CloudLoginDiagnostics.report(c).contains("部分记录暂时无法保存"),"failed apply explicit");prefs(c).denyCommit=false;CloudLoginDiagnostics.record(c,"AUTH_IDLE");v(!CloudLoginDiagnostics.report(c).contains("部分记录暂时无法保存"),"successful persistence recovers status");});
  test("null_context_does_not_create_false_start_or_throw",()->{CloudLoginDiagnostics.record(null,"AUTH_ERROR");CloudLoginDiagnostics.started(null);String a=CloudLoginDiagnostics.report(null);v(!a.contains("[PROCESS_STARTED]"),"no false persisted process marker");Context c=new Context();CloudLoginDiagnostics.started(c);eq(occurrences(stored(c),"PROCESS_STARTED"),1L,"later real context still initializes");});
  test("concurrent_recording_remains_bounded_and_parseable",()->{Context c=new Context();List<Thread> workers=new ArrayList<>();for(int n=0;n<8;n++){final int worker=n;Thread t=new Thread(()->{for(int i=0;i<50;i++)CloudLoginDiagnostics.record(c,(i+worker)%2==0?"AUTH_CONNECTING":"AUTH_ERROR");});workers.add(t);t.start();}for(Thread t:workers)t.join(5000);for(Thread t:workers)v(!t.isAlive(),"no diagnostic deadlock");String[] lines=stored(c).split("\\n");v(lines.length<=32,"concurrent bound");for(String line:lines)v(line.matches("[0-9]+\\|(PROCESS_STARTED|AUTH_CONNECTING|AUTH_ERROR)"),"only complete fixed records");});
  System.out.println("{\"ok\":true,\"cases\":"+cases+",\"assertions\":"+checks+"}");
 }
}'''

SERVICE_DIAGNOSTICS_TEST = r'''package com.sync.cinderbox.cloud;
import android.content.*;import android.os.*;import java.util.*;
public final class ServiceLoginDiagnosticsTest {
 static int checks,cases;static void v(boolean b,String m){checks++;if(!b)throw new AssertionError(m);}static String stored(Context c){return c.getSharedPreferences("cloud-login-diagnostics",0).getString("history","");}
 interface Action {void run()throws Exception;}static void test(String n,Action a)throws Exception{LoginDiagnosticsTest.reset();a.run();cases++;System.out.println("PASS "+n);}
 static CloudService service(){return BackgroundAuthReviewTest.service();}static Bundle login(){return BackgroundAuthReviewTest.login("login");}
 public static void main(String[] args)throws Exception{
  test("foreground_preparation_is_recorded_only_in_cloud_service",()->{CloudService s=service();long token=CloudService.prepareAuthentication(s);v(stored(s).isEmpty(),"caller-side static prepare does not use cross-process preferences");s.onStartCommand(s.startIntents.get(0),0,1);String log=stored(s);v(log.contains("|AUTH_PREPARE\n")&&log.contains("|PROTECTION_STARTED\n"),"cloud service preparation and start recorded");String report=CloudLoginDiagnostics.report(s);v(report.contains("登录通知服务：运行中")&&report.contains("CPU 保活：已持有"),"actual resources sampled");v(token>0,"original token contract");});
  test("login_cancel_records_only_codes_and_preserves_original_actions",()->{CloudService s=service();Bundle b=login();b.putString("password","synthetic-secret-never-log");b.putString("username","synthetic-account-never-log");BackgroundAuthReviewTest.send(s,b);CloudRuntime.current.runQueue();Handler.advance(0);v(stored(s).contains("|AUTH_REQUESTED\n"),"explicit request recorded");s.onStartCommand(BackgroundAuthReviewTest.cancel(),0,2);String log=stored(s),report=CloudLoginDiagnostics.report(s);v(log.contains("|AUTH_CANCELLED\n")&&log.contains("|PROTECTION_RELEASED\n"),"cancel and release recorded");v(!log.contains("synthetic-")&&!report.contains("synthetic-"),"credential and account inputs never reach diagnostic output");v(CloudRuntime.current.network.cancelCalls==1,"original cancel exactly once");v(!((android.app.Service)s).foreground&&!s.power.lock.isHeld(),"actual resources released");});
  test("foreground_denial_has_fixed_code_without_exception_message",()->{CloudService s=service();s.denyForeground=true;BackgroundAuthReviewTest.send(s,login());String log=stored(s);v(log.contains("|PROTECTION_START_FAILED\n"),"fixed failure event recorded");v(!log.contains("SecurityException")&&!log.contains("synthetic"),"exception details never persisted");v(CloudRuntime.current.network.authCalls==0,"failure still prevents authentication");v(CloudLoginDiagnostics.report(s).contains("登录通知服务：未运行"),"failed FGS not reported active");});
  test("incoming_status_rechecks_actual_wakelock",()->{CloudService s=service();BackgroundAuthReviewTest.send(s,login());CloudRuntime.current.runQueue();Handler.advance(0);s.power.lock.held=false;BackgroundAuthReviewTest.send(s,BackgroundAuthReviewTest.login("status"));String report=CloudLoginDiagnostics.report(s);v(report.contains("登录通知服务：运行中"),"actual FGS still active");v(report.contains("CPU 保活：未持有"),"expired or released lock not stale true");});
  test("system_timeout_and_service_destroy_are_recorded",()->{CloudService s=service();BackgroundAuthReviewTest.send(s,login());CloudRuntime.current.runQueue();Handler.advance(0);s.onTimeout(3,1);s.onDestroy();String log=stored(s);v(log.contains("|AUTH_TIMEOUT\n")&&log.contains("|SERVICE_DESTROYED\n"),"timeout and lifecycle codes retained");v(CloudRuntime.current.network.cancelCalls==1,"timeout and destroy do not duplicate cancellation");v(!((android.app.Service)s).foreground&&!s.power.lock.isHeld(),"termination resources released");});
  System.out.println("{\"ok\":true,\"cases\":"+cases+",\"assertions\":"+checks+"}");
 }
}'''


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_review():
    BUILD.mkdir(parents=True, exist_ok=True)
    tree = ast.parse((ROOT / 'tools/review-harnesses/run_background_auth_review.py').read_text(encoding='utf-8-sig'))
    fixtures = ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'FILES' for t in n.targets)))
    fixtures.pop('com/sync/cinderbox/cloud/CloudLoginDiagnostics.java')
    context = fixtures['android/content/Context.java']
    anchor = 'public class Context {'
    assert context.count(anchor) == 1
    fixtures['android/content/Context.java'] = context.replace(anchor, anchor + 'public static final int MODE_PRIVATE=0;public final Map<String,SharedPreferences> preferences=new HashMap<>();public boolean denyPreferences;public SharedPreferences getSharedPreferences(String n,int mode){if(mode!=MODE_PRIVATE)throw new AssertionError("non-private diagnostics");if(denyPreferences)throw new SecurityException("synthetic inaccessible preferences");return preferences.computeIfAbsent(n,k->new SharedPreferences());}')
    fixtures['android/content/SharedPreferences.java'] = SHARED_PREFERENCES
    fixtures['android/os/Process.java'] = 'package android.os;public final class Process {public static int myPid(){return 789;}}'
    clock = fixtures['android/os/SystemClock.java']
    fixtures['android/os/SystemClock.java'] = clock.replace('static long token;', 'static long token;public static long elapsedRealtime(){return Handler.now;}')
    fixtures['com/sync/cinderbox/cloud/LoginDiagnosticsTest.java'] = DIAGNOSTICS_TEST
    fixtures['com/sync/cinderbox/cloud/ServiceLoginDiagnosticsTest.java'] = SERVICE_DIAGNOSTICS_TEST
    generated = []
    source = BUILD / 'src'
    classes = BUILD / 'classes'
    for name, value in fixtures.items():
        if name.endswith('BackgroundAuthReviewTest.java'):
            value = value.replace('s.foreground,', '((android.app.Service)s).foreground,')
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding='utf-8')
        generated.append(path)
    production = [PROD / (n + '.java') for n in ('CloudLoginDiagnostics', 'CloudAuthKeepAlive', 'CloudService', 'CloudIpc')]
    classes.mkdir(parents=True, exist_ok=True)
    report = {'ok': False, 'source_sha256': {p.relative_to(ROOT).as_posix(): sha(p) for p in production + [Path(__file__).resolve()]},
              'scope': 'Complete production diagnostics, Service, keep-alive and IPC; fake Android/preferences and fake Runtime/network. No real accounts, device, Steam, saved-session storage, or cloud saves.',
              'modeled_restart_only': True, 'real_android_process_death_tested': False,
              'android_preferences_writes_are_asynchronous': True, 'abrupt_kill_tail_durability_not_guaranteed': True,
              'fixture_sha256': {p.relative_to(BUILD).as_posix(): sha(p) for p in generated}}
    try:
        compiled = subprocess.run([str(JDK / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-d', str(classes), *map(str, production + generated)], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
        (BUILD / 'compile.txt').write_text(compiled.stdout + compiled.stderr, encoding='utf-8')
        assert compiled.returncode == 0, compiled.stdout + compiled.stderr
        for name, key in [('LoginDiagnosticsTest', 'diagnostics_jvm'), ('ServiceLoginDiagnosticsTest', 'service_diagnostics_jvm'), ('BackgroundAuthReviewTest', 'service_jvm')]:
            result = subprocess.run([str(JDK / 'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(classes), 'com.sync.cinderbox.cloud.' + name], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
            (BUILD / (key + '.txt')).write_text(result.stdout + result.stderr, encoding='utf-8')
            assert result.returncode == 0, result.stdout + result.stderr
            record = json.loads(next(line for line in result.stdout.splitlines() if line.startswith('{"ok":')))
            assert record['ok']
            report[key] = record
            print(key + ': ' + json.dumps(record))
        android_out = BUILD / 'android35-classes'
        android_out.mkdir(parents=True, exist_ok=True)
        # Complete helper and Service compile against actual Android. Runtime alone
        # remains the explicit double; no preference/framework doubles enter here.
        real = subprocess.run([str(JDK / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-cp', str(ANDROID), '-d', str(android_out), *map(str, production), str(source / 'com/sync/cinderbox/cloud/CloudRuntime.java')], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
        (BUILD / 'android35-compile.txt').write_text(real.stdout + real.stderr, encoding='utf-8')
        assert real.returncode == 0, real.stdout + real.stderr
        report['android35_helper_service_compile'] = {'passed': True, 'android_jar_sha256': sha(ANDROID), 'actual_production': [p.name for p in production], 'runtime_double': True}
        report['ok'] = True
    finally:
        (BUILD / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


class LoginDiagnosticsTests(unittest.TestCase):
    def test_production_diagnostics_service_and_android35(self):
        self.assertTrue(run_review()['ok'])


if __name__ == '__main__':
    unittest.main()
