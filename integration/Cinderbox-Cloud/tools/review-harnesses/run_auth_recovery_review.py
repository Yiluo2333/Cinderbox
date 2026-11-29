"""Exercise full authenticator recovery with synthetic CM/futures and real coroutines.

No account, device or network is used. --source tests an archived baseline;
the same SDK-shaped fixtures retain failures and exact input hashes.
"""
from __future__ import annotations
import argparse,json,os,re,sys
from pathlib import Path
import run_mobile_approval_review as mobile
import run_login_reentry_review as shared
ROOT=shared.ROOT
AUTH=mobile.AUTH

def fixtures():
    out=dict(mobile.FIXTURES)
    out['FakeManager.kt']=out['FakeManager.kt'].replace(
        'fun connect(){connectionState.value=ConnectionState.CONNECTED}',
        'fun connect(){env.connectCalls.incrementAndGet();if(env.connectFailures.getAndUpdate{if(it>0)it-1 else 0}>0)throw java.io.IOException("synthetic temporary network loss");connectionState.value=ConnectionState.CONNECTED;callbackMgr.emit(`in`.dragonbra.javasteam.steam.steamclient.callbacks.ConnectedCallback())}'
    ).replace(
        'fun onDisconnected(userInitiated:Boolean):DisconnectDisposition{isLoggedIn=false;',
        'fun onDisconnected(userInitiated:Boolean):DisconnectDisposition{isLoggedIn=false;connectionState.value=ConnectionState.DISCONNECTED;'
    )
    out['FakeSteam.kt']=out['FakeSteam.kt'].replace(
        'env.poll(scope)',
        'env.poll(scope).also {env.lastPoll.set(it);env.pollSessions.add(System.identityHashCode(this))}'
    ).replace(
        'env.guardAccepted=true;return CompletableFuture.completedFuture(Unit)',
        '''if(env.dropOnGuard){env.dropOnGuard=false;env.manager.callbackMgr.emit(`in`.dragonbra.javasteam.steam.steamclient.callbacks.DisconnectedCallback());return CompletableFuture<Unit>().also{it.cancel(true)}}
  env.guardAccepted=true;return CompletableFuture.completedFuture(Unit)'''
    ).replace(
        '=CompletableFuture.completedFuture(QrAuthSession(env))',
        '=CompletableFuture.completedFuture(QrAuthSession(env)).also{env.qrBegins.incrementAndGet()}'
    )
    out['Harness.kt']=out['Harness.kt'].replace(
        'class Env {',
        '''class Env {
 val connectCalls=AtomicInteger();val qrBegins=AtomicInteger();val connectFailures=AtomicInteger()
 val pollSessions=java.util.concurrent.ConcurrentHashMap.newKeySet<Int>()
 val lastPoll=java.util.concurrent.atomic.AtomicReference<CompletableFuture<AuthPollResult?>?>()
 @Volatile var dropOnGuard=false
'''
    ).replace('fun main(args:Array<String>)=runBlocking {','fun inheritedMain(args:Array<String>)=runBlocking {')
    out['Harness.kt']+=r'''

fun drop(t:Fixture) {
 t.m.callbackMgr.emit(`in`.dragonbra.javasteam.steam.steamclient.callbacks.DisconnectedCallback())
 t.e.lastPoll.get()?.cancel(true)
}
suspend fun recovered(t:Fixture,job:Job) {
 withTimeout(12_000){job.join()}
 v(t.a.authState.value is AuthState.LoggedIn,"Original challenge did not recover to LoggedIn")
 v(t.m.isLoggedIn&&t.s.hasSession(),"Recovered logon did not commit its account")
 v(t.e.pollSessions.size==1,"Reconnect replaced the active auth session")
 v(t.e.maxPolls.get()==1,"Reconnect overlapped SDK poll children")
}
fun main(args:Array<String>)=runBlocking {
 inheritedMain(args)
 case("approve_disconnect_resumes_original_challenge_without_credentials_replay") {fixture {t->
  t.e.pollDelay=5000;val job=login(t,"APPROVE");waiting(t);eventually("No pending poll"){t.e.activePolls.get()==1}
  drop(t);t.e.pollDelay=15;t.e.phoneApproved=true;recovered(t,job)
  v(t.e.beginCalls.get()==1&&t.e.connectCalls.get()==2,"Credentials replayed or no reconnect")
 }}
 case("qr_disconnect_preserves_session_and_never_begins_another_qr") {fixture {t->
  t.e.pollDelay=5000;val job=launch{t.a.loginWithQR()};eventually("No QR poll"){t.e.activePolls.get()==1}
  drop(t);t.e.pollDelay=15;t.e.phoneApproved=true;recovered(t,job)
  v(t.e.qrBegins.get()==1&&t.e.beginCalls.get()==0,"QR recreated or password login started")
 }}
 case("disconnect_waits_for_cancelled_sdk_cleanup_before_reconnect") {fixture {t->
  t.e.pollDelay=5000;t.e.blockCancelledPollCleanup=true;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1}
  drop(t);eventually("SDK child not cancelled"){t.e.cleanupStarted.get()==1};delay(100)
  v(t.e.connectCalls.get()==1&&t.e.polls.get()==1,"New CM/poll overlapped old child cleanup")
  t.e.pollDelay=15;t.e.phoneApproved=true;t.e.cleanupRelease.complete(Unit);recovered(t,job)
  v(t.e.cleanupFinished.get()==1,"Cancelled child cleanup did not finish")
 }}
 case("future_cancel_before_disconnect_callback_uses_later_epoch") {fixture {t->
  t.e.pollDelay=5000;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1}
  t.e.lastPoll.get()!!.cancel(true);delay(100);drop(t);t.e.pollDelay=15;t.e.phoneApproved=true;recovered(t,job)
  v(t.e.beginCalls.get()==1,"Delayed callback replayed credentials")
 }}
 case("two_connection_losses_reuse_one_challenge") {fixture {t->
  t.e.pollDelay=5000;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1};drop(t)
  eventually("First reconnect missing",7000){t.e.connectCalls.get()==2&&t.e.activePolls.get()==1}
  drop(t);t.e.pollDelay=15;t.e.phoneApproved=true;recovered(t,job)
  v(t.e.beginCalls.get()==1&&t.e.connectCalls.get()==3,"Second loss recreated challenge")
 }}
 case("explicit_cancel_during_reconnect_prevents_late_authentication") {fixture {t->
  t.e.pollDelay=5000;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1};drop(t)
  eventually("Reconnect state missing"){t.a.authState.value is AuthState.Connecting};t.a.cancelLogin();t.e.phoneApproved=true
  withTimeout(900){job.join()};delay(100);t.m.callbackMgr.emit(LoggedOnCallback())
  v(!t.s.hasSession()&&!t.m.isLoggedIn&&t.e.logonCalls.get()==0,"Cancelled recovery committed late login")
  v(t.e.connectCalls.get()==1,"Cancelled backoff connected")
 }}
 case("outer_deadline_cancels_recovery_without_resetting_timeout") {fixture {t->
  t.e.pollDelay=5000;val job=async{runCatching{withTimeout(250){t.a.login("synthetic-account","synthetic-password")}}.exceptionOrNull()}
  waiting(t);eventually("No poll"){t.e.activePolls.get()==1};drop(t)
  v(withTimeout(1500){job.await()} is TimeoutCancellationException,"Parent deadline retried")
  v(!t.s.hasSession()&&t.e.connectCalls.get()==1,"Expired recovery connected/persisted")
 }}
 case("guard_wait_survives_disconnect_without_automatic_code_submission") {fixture {t->
  t.e.confirmations=listOf(DEVICE);val job=login(t,"GUARD");eventually("No code challenge"){t.a.authState.value is AuthState.WaitingFor2FA}
  drop(t);delay(50);v(t.e.guardCalls.get()==0,"Disconnect sent a code without user input")
  v(t.a.submit2FACode("FRESH"),"Original Guard challenge rejected user input");recovered(t,job)
  v(t.e.guardCalls.get()==1&&t.e.lastGuardCode=="FRESH"&&t.e.beginCalls.get()==1,"Guard recreated or code duplicated")
 }}
 case("ambiguous_guard_transmission_requires_fresh_code_after_reconnect") {fixture {t->
  t.e.confirmations=listOf(DEVICE);t.e.dropOnGuard=true;val job=login(t,"GUARD");eventually("No code challenge"){t.a.authState.value is AuthState.WaitingFor2FA}
  v(t.a.submit2FACode("FIRST"),"First code refused");eventually("Reconnect never started"){t.a.authState.value is AuthState.Connecting}
  eventually("Fresh code challenge missing",7000){t.a.authState.value is AuthState.WaitingFor2FA}
  v(t.e.guardCalls.get()==1,"Ambiguous code retransmitted automatically")
  v(t.a.submit2FACode("SECOND"),"Fresh code refused");recovered(t,job)
  v(t.e.guardCalls.get()==2&&t.e.lastGuardCode=="SECOND","Fresh Guard code not used")
 }}
 case("token_logon_disconnect_reuses_result_and_rejects_old_callback") {fixture {t->
  t.e.phoneApproved=true;t.e.holdLogon=true;val job=login(t);eventually("No token logon"){t.e.logonCalls.get()==1}
  drop(t);t.m.callbackMgr.emit(LoggedOnCallback());v(!t.s.hasSession(),"Old transport committed tokens")
  t.e.holdLogon=false;recovered(t,job)
  v(t.e.beginCalls.get()==1&&t.e.logonCalls.get()==2,"Token recovery restarted credentials")
 }}
 case("poll_expiration_is_terminal_not_retried_as_disconnect") {fixture {t->
  t.e.failPoll=true;val job=login(t);withTimeout(1800){job.join()}
  v(t.a.authState.value is AuthState.Error&&!t.s.hasSession(),"Expired challenge accepted")
  v(t.e.beginCalls.get()==1&&t.e.connectCalls.get()==1,"Expired challenge retried")
 }}
 case("internal_transport_replacement_during_token_logon_is_resumable") {fixture {t->
  t.e.phoneApproved=true;t.e.holdLogon=true;val job=login(t);eventually("No token logon"){t.e.logonCalls.get()==1}
  t.m.callbackMgr.emit(`in`.dragonbra.javasteam.steam.steamclient.callbacks.DisconnectedCallback(true))
  t.m.callbackMgr.emit(LoggedOnCallback());v(!t.s.hasSession(),"Internal replacement accepted stale callback")
  t.e.holdLogon=false;recovered(t,job)
  v(t.e.beginCalls.get()==1&&t.e.logonCalls.get()==2,"Internal replacement restarted credential authentication")
 }}
 case("temporary_network_io_failure_uses_bounded_retry_without_replaying_credentials") {fixture {t->
  t.e.pollDelay=5000;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1}
  t.e.connectFailures.set(1);drop(t);t.e.pollDelay=15;t.e.phoneApproved=true;recovered(t,job)
  v(t.e.connectCalls.get()==3&&t.e.beginCalls.get()==1,"I/O failure ended recovery or replayed credentials")
 }}
 case("unrelated_future_cancellation_does_not_create_reconnect") {fixture {t->
  t.e.pollDelay=5000;val job=login(t);waiting(t);eventually("No poll"){t.e.activePolls.get()==1};t.e.lastPoll.get()!!.cancel(true)
  withTimeout(2500){job.join()};v(t.e.connectCalls.get()==1&&t.e.beginCalls.get()==1,"Unconfirmed cancellation retried")
  v(!t.s.hasSession(),"Unconfirmed cancellation persisted credentials")
  v(t.a.authState.value is AuthState.Idle,"Cancelled SDK call left a phantom busy login")
 }}
 case("reconnect_backoff_and_count_are_finite") {
  var time=1L
  val cls=Class.forName("com.sync.cinderbox.cloud.network.steam.AuthReconnectBudget")
  val clock:()->Long={time};val ctor=cls.declaredConstructors.first{it.parameterCount==1}.also{it.isAccessible=true}
  val budget=ctor.newInstance(clock);val next=cls.getDeclaredMethod("nextDelayMillis").also{it.isAccessible=true}
  val delays=List(24){next.invoke(budget) as Long?}
  v(delays.take(3)==listOf(2000L,4000L,8000L)&&delays.drop(3).all{it==8000L},"Backoff changed or unbounded")
  v(next.invoke(budget)==null,"Reconnect count not capped")
 }
 case("reconnect_elapsed_window_is_bounded_independently_of_call_count") {
  var time=1L
  val cls=Class.forName("com.sync.cinderbox.cloud.network.steam.AuthReconnectBudget")
  val clock:()->Long={time};val ctor=cls.declaredConstructors.first{it.parameterCount==1}.also{it.isAccessible=true}
  val budget=ctor.newInstance(clock);val next=cls.getDeclaredMethod("nextDelayMillis").also{it.isAccessible=true}
  v(next.invoke(budget)==2000L,"First backoff missing")
  time+=180_000_000_000L;v(next.invoke(budget)==null,"Elapsed recovery deadline was extended")
 }
 val ok=results.all{it.ok}
 println("{\"ok\":"+ok+",\"assertions\":"+assertions+",\"cases\":["+results.joinToString(","){"{\"name\":"+q(it.name)+",\"ok\":"+it.ok+",\"assertions\":"+it.assertions+",\"message\":"+q(it.message)+"}"}+"]}")
 if(!ok)kotlin.system.exitProcess(1)
}
'''
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=AUTH)
    p.add_argument('--label',default='current')
    p.add_argument('--allow-failures',action='store_true')
    args=p.parse_args()
    if not re.fullmatch('[a-zA-Z0-9_-]{1,64}',args.label):p.error('Invalid label')
    output=ROOT/'build/review-harnesses/auth-recovery'/args.label
    generated=output/'src';generated.mkdir(parents=True,exist_ok=True)
    paths=[]
    for name,content in fixtures().items():
        f=generated/name;f.write_text(content,encoding='utf8');paths.append(f)
    compiler=[shared.existing(*c) for c in shared.COMPILER]
    runtime=[compiler[1],compiler[5],compiler[6]]
    actual=[args.source.resolve(),mobile.COORDINATOR]
    inputs=[{'path':str(f),'sha256':shared.sha256(f)} for f in actual]
    jar=output/'actual-auth-recovery.jar'
    command=[str(shared.JDK/'bin/java.exe'),'-Xmx1g','-cp',os.pathsep.join(map(str,compiler)),
        'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler','-jvm-target','11','-no-stdlib','-no-reflect',
        '-module-name','cinderbox_auth_recovery_review','-classpath',os.pathsep.join(map(str,runtime)),
        '-d',str(jar),*map(str,actual),*map(str,paths)]
    built=shared.command(command,output/'compile.log')
    report={'ok':False,'actual_full_authenticator':True,'actual_coordinator':True,'source':inputs,
        'compiler_exit_code':built.returncode,'compile_command':command,'runner_sha256':shared.sha256(__file__),
        'fixtures':[{'path':str(f),'sha256':shared.sha256(f)} for f in paths],
        'real_coroutines':'1.10.2','real_network':False,'real_steam':False,'android_device':False,
        'scope':'Full actual authenticator; synthetic SDK sessions, CM/cancellations, in-memory store; not phone validation'}
    if built.returncode==0:
        for f in inputs:
            if shared.sha256(f['path'])!=f['sha256']:raise RuntimeError('Production source changed during compilation')
        run=[str(shared.JDK/'bin/java.exe'),'-cp',os.pathsep.join(map(str,[jar,*runtime])),'review.HarnessKt','--include-background-cancel-cases']
        ran=shared.command(run,output/'run.log',timeout=100)
        report.update(run_exit_code=ran.returncode,run_command=run,jar_sha256=shared.sha256(jar))
        lines=[line for line in ran.stdout.splitlines() if line.startswith('{"ok":')]
        if lines:report.update(json.loads(lines[-1]));report['ok']=report['ok'] and ran.returncode==0
    target=output/'result.json';target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'ok':report['ok'],'cases':len(report.get('cases',[])),'assertions':report.get('assertions',0),'failed_cases':[x['name'] for x in report.get('cases',[]) if not x['ok']],'result':str(target)}))
    return 0 if report['ok'] or args.allow_failures else 1

if __name__=='__main__':sys.exit(main())
