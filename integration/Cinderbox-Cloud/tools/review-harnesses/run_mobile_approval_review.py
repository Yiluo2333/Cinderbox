"""Compile the actual SteamAuthenticator/coordinator with synthetic Steam and Android.

Real coroutines drive the whole public credential-login path. No network,
Android device, real account, Keystore, or real Steam SDK transport is used.
"""
from __future__ import annotations
import argparse,json,os,re,sys
from pathlib import Path
import run_login_reentry_review as shared
ROOT=shared.ROOT
AUTH=ROOT/'cloud-network/src/main/kotlin/com/sync/cinderbox/cloud/network/steam/SteamAuthenticator.kt'
COORDINATOR=AUTH.with_name('AuthAttemptCoordinator.kt')
FIXTURES={
'Context.kt':r'''package android.content
class Context { companion object { const val CONNECTIVITY_SERVICE="connectivity" };fun getSystemService(name:String):Any=android.net.ConnectivityManager() }
''',
'Connectivity.kt':r'''package android.net
class Network
class ConnectivityManager {val activeNetwork:Network?=Network();fun getNetworkCapabilities(n:Network):NetworkCapabilities?=NetworkCapabilities()}
class NetworkCapabilities {companion object {const val NET_CAPABILITY_INTERNET=12};fun hasCapability(c:Int)=true}
''',
'Logger.kt':r'''package com.sync.cinderbox.cloud.network.logging
object AppLogger {fun d(t:String,m:String){};fun i(t:String,m:String){};fun w(t:String,m:String){};fun e(t:String,m:String,e:Throwable?=null){}}
''',
'EResult.kt':r'''package in.dragonbra.javasteam.enums
enum class EResult { OK,InvalidPassword,Expired,TwoFactorCodeMismatch,InvalidLoginAuthCode,AccountLogonDenied,AccountLoginDeniedNeedTwoFactor,Fail }
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.'),
'GuardTypes.kt':r'''package in.dragonbra.javasteam.protobufs.steamclient
object SteammessagesAuthSteamclient {enum class EAuthSessionGuardType {k_EAuthSessionGuardType_Unknown,k_EAuthSessionGuardType_None,k_EAuthSessionGuardType_DeviceCode,k_EAuthSessionGuardType_EmailCode,k_EAuthSessionGuardType_DeviceConfirmation}}
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.'),
'ConnectedCallbacks.kt':r'''package in.dragonbra.javasteam.steam.steamclient.callbacks
class ConnectedCallback
class DisconnectedCallback(val isUserInitiated:Boolean=false)
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.'),
'UserCallbacks.kt':r'''package in.dragonbra.javasteam.steam.handlers.steamuser.callback
import in.dragonbra.javasteam.enums.EResult
class SteamID {fun convertToUInt64():Long=76561198000000001L}
class LoggedOnCallback(val result:EResult=EResult.OK,val cellID:Int=7,val clientSteamID:SteamID?=SteamID())
class LoggedOffCallback(val result:EResult=EResult.OK)
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.').replace('import in.','import '+chr(96)+'in'+chr(96)+'.'),
'LicenseCallback.kt':r'''package in.dragonbra.javasteam.steam.handlers.steamapps.callback
class LicenseListCallback(val licenseList:List<String> = emptyList())
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.'),
'LogOnDetails.kt':r'''package in.dragonbra.javasteam.steam.handlers.steamuser
class LogOnDetails {var username:String="";var accessToken:String="";var shouldRememberPassword=false}
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.'),
'FakeSteam.kt':r'''package in.dragonbra.javasteam.steam.authentication
import review.Env
import in.dragonbra.javasteam.enums.EResult
import in.dragonbra.javasteam.protobufs.steamclient.SteammessagesAuthSteamclient.EAuthSessionGuardType
import kotlinx.coroutines.*
import java.util.concurrent.CompletableFuture
class AuthSessionDetails {var username="";var password="";var deviceFriendlyName="";var persistentSession=false}
class AuthPollResult(val accountName:String="synthetic-account",val refreshToken:String="synthetic-refresh",val accessToken:String="synthetic-access")
class AuthenticationException(message:String,val result:EResult=EResult.Fail):RuntimeException(message)
class Confirmation(val confirmationType:EAuthSessionGuardType)
open class AuthSession(val env:Env) {
 val pollingInterval:Float get()=.002f
 fun pollAuthSessionStatus(scope:CoroutineScope):CompletableFuture<AuthPollResult?> = env.poll(scope)
}
class CredentialsAuthSession(env:Env):AuthSession(env) {
 val allowedConfirmations get()=env.confirmations.map {Confirmation(it)}
 fun sendSteamGuardCode(code:String,type:EAuthSessionGuardType,scope:CoroutineScope):CompletableFuture<Unit> {
  env.guardCalls.incrementAndGet();env.guardDuringPoll.set(env.activePolls.get())
  env.lastGuardType=type;env.lastGuardCode=code
  if(env.invalidCodes.getAndUpdate {if(it>0)it-1 else 0}>0) return CompletableFuture.failedFuture(AuthenticationException("synthetic mismatch",if(type==EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceCode)EResult.TwoFactorCodeMismatch else EResult.InvalidLoginAuthCode))
  env.guardAccepted=true;return CompletableFuture.completedFuture(Unit)
 }
}
fun interface IChallengeUrlChanged {fun onChanged(session:QrAuthSession?)}
class QrAuthSession(env:Env):AuthSession(env) {var challengeUrlChanged:IChallengeUrlChanged?=null;val challengeUrl="https://s.team/q/TEST-NOT-REAL"}
class SteamAuthentication(val env:Env) {
 fun beginAuthSessionViaCredentials(details:AuthSessionDetails,scope:CoroutineScope):CompletableFuture<CredentialsAuthSession> {
  env.beginCalls.incrementAndGet();env.credentialsSeen=details.username=="synthetic-account" && details.password=="synthetic-password";return CompletableFuture.completedFuture(CredentialsAuthSession(env))
 }
 fun beginAuthSessionViaQR(details:AuthSessionDetails,scope:CoroutineScope)=CompletableFuture.completedFuture(QrAuthSession(env))
}
'''.replace('package in.','package '+chr(96)+'in'+chr(96)+'.').replace('import in.','import '+chr(96)+'in'+chr(96)+'.'),
'FakeManager.kt':r'''package com.sync.cinderbox.cloud.network.steam
import review.Env
import in.dragonbra.javasteam.steam.handlers.steamuser.LogOnDetails
import in.dragonbra.javasteam.steam.handlers.steamuser.callback.LoggedOnCallback
import kotlinx.coroutines.flow.MutableStateFlow
import java.util.concurrent.ConcurrentHashMap
class CallbackMgr {
 private val callbacks=ConcurrentHashMap<Class<*>,(Any)->Unit>()
 fun <T:Any> subscribe(type:Class<T>,callback:(T)->Unit){callbacks[type]={value->callback(type.cast(value))}}
 fun emit(value:Any){callbacks[value.javaClass]?.invoke(value)}
}
enum class ConnectionState {DISCONNECTED,CONNECTED,LOGGED_IN}
enum class DisconnectDisposition {RETRY_PENDING,DISCONNECTED}
class SteamClientManager(val env:Env) {
 val callbackMgr=CallbackMgr();val client=env;val connectionState=MutableStateFlow(ConnectionState.DISCONNECTED)
 @Volatile var isLoggedIn=false
 val user=User(this)
 init {env.manager=this}
 class User(val manager:SteamClientManager){fun logOn(details:LogOnDetails){val e=manager.env;e.logonCalls.incrementAndGet();e.logonUsername=details.username;e.logonToken=details.accessToken;e.remember=details.shouldRememberPassword;if(!e.holdLogon)manager.callbackMgr.emit(LoggedOnCallback())}}
 fun connect(){connectionState.value=ConnectionState.CONNECTED}
 fun disconnect(){isLoggedIn=false;connectionState.value=ConnectionState.DISCONNECTED}
 fun onConnected(){connectionState.value=ConnectionState.CONNECTED}
 fun onLoggedIn(){isLoggedIn=true;connectionState.value=ConnectionState.LOGGED_IN}
 fun onLoggedOff(){isLoggedIn=false}
 fun onDisconnected(userInitiated:Boolean):DisconnectDisposition{isLoggedIn=false;return DisconnectDisposition.DISCONNECTED}
 fun retryPendingConnection()=false
 fun abandonPendingRetry(){}
 fun cancelConnectingAttempt(){disconnect()}
 fun updateLicenses(licenses:List<String>){}
 fun destroy(){disconnect()}
}
class SteamSessionStore {
 var username:String?=null;var accessToken:String?=null;var refreshToken:String?=null;var steamId:Long=0;var cellId:Int=0
 fun hasSession()=username!=null&&refreshToken!=null
 fun clear(){username=null;accessToken=null;refreshToken=null;steamId=0;cellId=0}
}
'''.replace('import in.','import '+chr(96)+'in'+chr(96)+'.'),
'Harness.kt':r'''package review
import android.content.Context
import com.sync.cinderbox.cloud.network.steam.*
import in.dragonbra.javasteam.enums.EResult
import in.dragonbra.javasteam.protobufs.steamclient.SteammessagesAuthSteamclient.EAuthSessionGuardType
import in.dragonbra.javasteam.steam.authentication.*
import in.dragonbra.javasteam.steam.handlers.steamuser.callback.LoggedOnCallback
import kotlinx.coroutines.*
import kotlinx.coroutines.future.future
import java.util.concurrent.CompletableFuture
import java.util.concurrent.atomic.AtomicInteger
import java.lang.reflect.InvocationTargetException
import kotlin.coroutines.intrinsics.suspendCoroutineUninterceptedOrReturn
val MOBILE=EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceConfirmation
val DEVICE=EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceCode
val EMAIL=EAuthSessionGuardType.k_EAuthSessionGuardType_EmailCode
val NONE=EAuthSessionGuardType.k_EAuthSessionGuardType_None
class Env {
 lateinit var manager:SteamClientManager
 var confirmations=listOf(MOBILE,DEVICE)
 @Volatile var phoneApproved=false
 @Volatile var guardAccepted=false
 @Volatile var holdLogon=false
 @Volatile var pollDelay=15L
 @Volatile var failPoll=false
 @Volatile var credentialsSeen=false
 @Volatile var logonUsername=""
 @Volatile var logonToken=""
 @Volatile var remember=false
 @Volatile var blockCancelledPollCleanup=false
 @Volatile var lastGuardType:EAuthSessionGuardType?=null
 @Volatile var lastGuardCode=""
 val cleanupRelease=CompletableDeferred<Unit>()
 val cleanupStarted=AtomicInteger();val cleanupFinished=AtomicInteger()
 val beginCalls=AtomicInteger();val polls=AtomicInteger();val activePolls=AtomicInteger();val maxPolls=AtomicInteger();val cancelledPolls=AtomicInteger();val guardCalls=AtomicInteger();val guardDuringPoll=AtomicInteger();val invalidCodes=AtomicInteger();val logonCalls=AtomicInteger()
 fun poll(scope:CoroutineScope):CompletableFuture<AuthPollResult?> {
  polls.incrementAndGet()
  // Model JavaSteam's future(parentScope): cancellation completes the future
  // before its coroutine child has necessarily finished non-cancellable cleanup.
  val future=scope.future(start=CoroutineStart.UNDISPATCHED) {
   val active=activePolls.incrementAndGet();maxPolls.updateAndGet {maxOf(it,active)}
   try {
    delay(pollDelay)
    if(failPoll){failPoll=false;throw AuthenticationException("synthetic rejected poll",EResult.Expired)}
    if(phoneApproved||guardAccepted)AuthPollResult() else null
   } finally {
    val cancelled=!currentCoroutineContext().isActive
    if(cancelled){
     cancelledPolls.incrementAndGet();cleanupStarted.incrementAndGet()
     if(blockCancelledPollCleanup)withContext(NonCancellable){cleanupRelease.await()}
    }
    activePolls.decrementAndGet()
    if(cancelled)cleanupFinished.incrementAndGet()
   }
  }
  return future
 }
}
class Fixture {val e=Env();val m=SteamClientManager(e);val s=SteamSessionStore();val a=SteamAuthenticator(Context(),m,s)}
var assertions=0
fun v(value:Boolean,message:String){assertions++;check(value){message}}
suspend fun eventually(message:String,timeout:Long=900,condition:()->Boolean){val ready=withTimeoutOrNull(timeout){while(!condition())delay(2);true};check(ready==true){message}}
suspend fun waiting(t:Fixture){eventually("missing mobile challenge"){t.a.authState.value is AuthState.WaitingForDeviceConfirmation}}
fun modeApi()=SteamAuthenticator::class.java.methods.singleOrNull {it.name=="login"&&it.parameterTypes.size==4&&it.parameterTypes[2].isEnum}
 ?:error("Explicit CredentialConfirmationMode login API is unavailable")
suspend fun explicitLogin(t:Fixture,mode:String) {
 val api=modeApi();val value=api.parameterTypes[2].enumConstants.firstOrNull {(it as Enum<*>).name==mode}
  ?:error("Explicit login mode $mode is unavailable")
 suspendCoroutineUninterceptedOrReturn<Unit> {continuation->
  try {api.invoke(t.a,"synthetic-account","synthetic-password",value,continuation)}
  catch(error:InvocationTargetException){throw error.targetException}
 }
}
suspend fun CoroutineScope.login(t:Fixture,mode:String?=null)=launch {if(mode==null)t.a.login("synthetic-account","synthetic-password")else explicitLogin(t,mode)}
suspend fun completed(t:Fixture,job:Job){withTimeout(1500){job.join()};v(t.a.authState.value is AuthState.LoggedIn,"Phone approved but Cinderbox did not reach LoggedIn");v(t.m.isLoggedIn,"Manager did not enter logged-in state");v(t.s.refreshToken=="synthetic-refresh"&&t.s.accessToken=="synthetic-access","New tokens were not saved after logon OK");v(t.e.logonToken=="synthetic-refresh"&&t.e.remember,"Token logon fields changed")}
suspend fun fixture(block:suspend CoroutineScope.(Fixture)->Unit)=coroutineScope {val t=Fixture();try{block(t)}finally{t.e.cleanupRelease.complete(Unit);t.a.destroy();eventually("poll leaked after fixture cleanup"){t.e.activePolls.get()==0}}}
data class Result(val name:String,val ok:Boolean,val assertions:Int,val message:String)
val results=mutableListOf<Result>()
suspend fun case(name:String,body:suspend ()->Unit){val before=assertions;try{body();results+=Result(name,true,assertions-before,"ok")}catch(e:Exception){results+=Result(name,false,assertions-before,e.javaClass.simpleName+": "+e.message)}}
fun q(s:String)="\""+s.replace("\\","\\\\").replace("\"","\\\"").replace("\n","\\n").replace("\r","\\r")+"\""
fun main(args:Array<String>)=runBlocking {
 case("phone_only_approval_automatically_completes_public_login") {fixture {t->
  val job=login(t);waiting(t);eventually("No poll before app confirmation"){t.e.polls.get()>0};v(!t.s.hasSession(),"Saved tokens before Steam logon");t.e.phoneApproved=true;completed(t,job);v(t.e.credentialsSeen,"Public credentials did not reach begin session");v(t.s.username=="synthetic-account"&&t.s.steamId==76561198000000001L&&t.s.cellId==7,"Completed logon identity not stored");v(t.e.maxPolls.get()==1,"Concurrent poll futures")
 }}
 case("phone_approved_before_first_poll_requires_no_app_tap") {fixture {t->t.e.phoneApproved=true;val job=login(t);completed(t,job);v(t.e.logonCalls.get()==1,"Duplicate token logon")}}
 case("manual_already_confirmed_button_reuses_poll_and_accepts_phone_result") {fixture {t->
  val job=login(t);waiting(t);v(t.a.submitDeviceConfirmation(true),"Manual approval hint rejected");v(t.a.submitDeviceConfirmation(true),"Repeated approval hint must remain idempotent");t.e.phoneApproved=true;completed(t,job);v(t.e.maxPolls.get()==1,"Manual hint started concurrent polls")
 }}
 case("code_fallback_cancels_mobile_poll_before_guard_send") {fixture {t->
  t.e.pollDelay=180;val job=login(t);waiting(t);eventually("Mobile poll never started"){t.e.activePolls.get()==1};val before=t.e.polls.get();v(t.a.submitDeviceConfirmation(false),"Code fallback rejected");eventually("Code challenge not shown"){t.a.authState.value is AuthState.WaitingFor2FA};v(t.a.submit2FACode("ABCDE"),"Code not accepted");completed(t,job);v(t.e.cancelledPolls.get()>0,"Mobile poll future not cancelled");v(t.e.polls.get()>before,"Post-code path reused a cancelled poll future");v(t.e.guardDuringPoll.get()==0,"Guard send overlapped mobile polling");v(t.e.maxPolls.get()==1,"Concurrent poll futures during fallback")
 }}
 case("mobile_only_confirmation_still_polls_automatically") {fixture {t->
  t.e.confirmations=listOf(MOBILE);val job=login(t);waiting(t);v(!(t.a.authState.value as AuthState.WaitingForDeviceConfirmation).canUseCode,"Unavailable code fallback advertised");v(!t.a.submitDeviceConfirmation(false),"Unavailable code fallback accepted");eventually("No automatic mobile-only polling"){t.e.polls.get()>0};t.e.phoneApproved=true;completed(t,job)
 }}
 case("manual_mobile_hint_preserves_later_code_fallback") {fixture {t->
  val job=login(t);waiting(t);v(t.a.submitDeviceConfirmation(true),"First mobile hint rejected");v(t.a.submitDeviceConfirmation(true),"Repeated mobile hint rejected");v(t.a.submitDeviceConfirmation(false),"Mobile hint consumed code fallback choice");eventually("Code challenge missing after mobile hints"){t.a.authState.value is AuthState.WaitingFor2FA};v(t.a.submit2FACode("ABCDE"),"Code submission rejected after mobile hints");completed(t,job);v(t.e.maxPolls.get()==1,"Hints/fallback caused concurrent polls")
 }}
 case("code_fallback_searches_all_allowed_confirmations") {fixture {t->
  t.e.confirmations=listOf(MOBILE,EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown,EMAIL);val job=login(t);waiting(t);v((t.a.authState.value as AuthState.WaitingForDeviceConfirmation).canUseCode,"Later code confirmation was not detected");v(t.a.submitDeviceConfirmation(false),"Later code fallback rejected");eventually("Later email challenge missing"){t.a.authState.value is AuthState.WaitingFor2FA};v(!(t.a.authState.value as AuthState.WaitingFor2FA).is2FACode,"Later email fallback became device code");v(t.a.submit2FACode("12345"),"Later code submission rejected");completed(t,job)
 }}
 case("device_code_only_waits_for_code_then_logs_in") {fixture {t->
  t.e.confirmations=listOf(DEVICE);val job=login(t);eventually("Code-only challenge missing"){t.a.authState.value is AuthState.WaitingFor2FA};v(t.e.polls.get()==0,"Code-only polling started before code");v(t.a.submit2FACode("ABCDE"),"Code-only submission rejected");completed(t,job)
 }}
 case("email_code_only_waits_for_code_then_logs_in") {fixture {t->
  t.e.confirmations=listOf(EMAIL);val job=login(t);eventually("Email challenge missing"){t.a.authState.value is AuthState.WaitingFor2FA};v(!(t.a.authState.value as AuthState.WaitingFor2FA).is2FACode,"Email challenge classified as device code");v(t.a.submit2FACode("12345"),"Email code rejected");completed(t,job)
 }}
 case("cancel_mobile_wait_cleans_poll_and_allows_new_attempt") {fixture {t->
  t.e.pollDelay=180;val first=login(t);waiting(t);eventually("No poll to cancel"){t.e.activePolls.get()==1};t.a.cancelLogin();withTimeout(900){first.join()};eventually("Cancelled poll remains active"){t.e.activePolls.get()==0};v(!t.s.hasSession(),"Cancelled login saved tokens");v(t.a.authState.value is AuthState.Idle,"Cancellation did not reset state");t.e.phoneApproved=true;completed(t,login(t));v(t.e.beginCalls.get()==2,"Retry was suppressed by stale attempt/input")
 }}
 case("short_outer_timeout_cleans_mobile_poll_and_allows_retry") {fixture {t->
  t.e.pollDelay=180;val first=async {runCatching {withTimeout(80){t.a.login("synthetic-account","synthetic-password")}}.exceptionOrNull()};v(withTimeout(900){first.await()} is TimeoutCancellationException,"Short real coroutine timeout not propagated");eventually("Timeout leaked polling"){t.e.activePolls.get()==0};v(!t.s.hasSession(),"Timeout persisted tokens");t.e.phoneApproved=true;completed(t,login(t))
 }}
 case("poll_authentication_error_releases_choice_for_retry") {fixture {t->
  t.e.failPoll=true;val first=login(t);withTimeout(1200){first.join()};v(t.a.authState.value is AuthState.Error,"Polling failure did not publish auth error");v(!t.s.hasSession(),"Rejected poll stored tokens");t.e.phoneApproved=true;completed(t,login(t));v(t.e.beginCalls.get()==2,"Polling error left stale pending choice")
 }}
 case("cancel_during_token_logon_ignores_late_callback") {fixture {t->
  t.e.phoneApproved=true;t.e.holdLogon=true;val first=login(t);eventually("Token logon not reached"){t.a.authState.value is AuthState.LoggingIn};v(!t.s.hasSession(),"Tokens saved before accepted logon callback");t.a.cancelLogin();withTimeout(900){first.join()};t.m.callbackMgr.emit(LoggedOnCallback());v(!t.s.hasSession()&&!t.m.isLoggedIn,"Late cancelled callback authenticated/stored session");t.e.holdLogon=false;completed(t,login(t))
 }}
 case("wrong_guard_code_can_retry_after_mobile_fallback") {fixture {t->
  t.e.invalidCodes.set(1);val job=login(t);waiting(t);v(t.a.submitDeviceConfirmation(false),"Fallback rejected");eventually("No initial challenge"){t.a.authState.value is AuthState.WaitingFor2FA};v(t.a.submit2FACode("WRONG"),"First code rejected locally");eventually("Wrong-code hint missing"){(t.a.authState.value as? AuthState.WaitingFor2FA)?.previousCodeWasIncorrect==true};v(t.a.submit2FACode("VALID"),"Retry code rejected");completed(t,job);v(t.e.guardCalls.get()==2,"Guard retry count changed");v(t.e.maxPolls.get()==1,"Guard retry started concurrent polls")
 }}
 case("no_guard_login_keeps_existing_immediate_poll_path") {fixture {t->t.e.confirmations=listOf(NONE);t.e.phoneApproved=true;completed(t,login(t));v(t.e.polls.get()==1,"No-guard login unexpectedly duplicated polls")}}
 for((label,allowed) in listOf(
  "mobile_first" to listOf(MOBILE,DEVICE,EMAIL),
  "mobile_after_codes_and_unknown" to listOf(DEVICE,EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown,EMAIL,MOBILE),
  "mobile_after_email" to listOf(EMAIL,MOBILE),
  "mobile_only" to listOf(MOBILE)
 )) case("explicit_approve_selects_mobile_$label") {
  modeApi();fixture {t->
   t.e.confirmations=allowed;val job=login(t,"APPROVE");waiting(t)
   v(!(t.a.authState.value as AuthState.WaitingForDeviceConfirmation).canUseCode,"Explicit Approve advertised a Guard-mode fallback")
   v(!t.a.submitDeviceConfirmation(false),"Explicit Approve switched to Guard mode")
   v(!t.a.submit2FACode("ABCDE"),"Explicit Approve accepted a code without a code challenge")
   eventually("Explicit Approve did not automatically poll"){t.e.polls.get()>0}
   v(t.e.guardCalls.get()==0,"Explicit Approve submitted a Guard code")
   t.e.phoneApproved=true;completed(t,job);v(t.e.maxPolls.get()==1,"Explicit Approve used concurrent SDK poll workers")
  }
 }
 for((label,allowed) in listOf(
  "none_only" to listOf(NONE),
  "none_before_mobile" to listOf(NONE,MOBILE),
  "none_after_mobile" to listOf(MOBILE,NONE)
 ))case("explicit_approve_accepts_no_guard_$label") {modeApi();fixture {t->
  t.e.confirmations=allowed;t.e.phoneApproved=true;completed(t,login(t,"APPROVE"));v(t.e.guardCalls.get()==0,"No-guard Approve submitted code");v(t.e.polls.get()==1,"No-guard Approve did not use immediate poll path")
 }}
 for((label,allowed) in listOf(
  "codes_only" to listOf(DEVICE,EMAIL),
  "unknown_only" to listOf(EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown),
  "empty" to emptyList()
 )) case("explicit_approve_rejects_unsupported_$label") {modeApi();fixture {t->
  t.e.confirmations=allowed;t.e.phoneApproved=true;val job=login(t,"APPROVE");withTimeout(900){job.join()}
  v(t.a.authState.value is AuthState.Error,"Explicit Approve did not reject unsupported confirmations")
  v(t.e.polls.get()==0&&t.e.guardCalls.get()==0&&t.e.logonCalls.get()==0,"Unsupported Approve silently selected another mode")
  v(!t.s.hasSession(),"Unsupported Approve persisted a session");v(!t.a.submit2FACode("ABCDE"),"Unsupported Approve left a code challenge")
 }}
 for((label,allowed,expected) in listOf(
  Triple("mobile_email_device",listOf(MOBILE,EMAIL,DEVICE),DEVICE),
  Triple("email_before_device",listOf(EMAIL,DEVICE,MOBILE),DEVICE),
  Triple("unknown_before_device",listOf(EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown,MOBILE,DEVICE),DEVICE),
  Triple("email_fallback_after_unknown",listOf(MOBILE,EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown,EMAIL),EMAIL)
 )) case("explicit_guard_selects_code_$label") {modeApi();fixture {t->
  t.e.confirmations=allowed;t.e.phoneApproved=true;val job=login(t,"GUARD")
  eventually("Explicit Guard did not immediately expose the code challenge"){t.a.authState.value is AuthState.WaitingFor2FA}
  v((t.a.authState.value as AuthState.WaitingFor2FA).is2FACode==(expected==DEVICE),"Explicit Guard selected the wrong code type")
  delay(30);v(t.a.authState.value is AuthState.WaitingFor2FA,"Phone approval bypassed the explicit Guard challenge")
  v(t.e.polls.get()==0&&t.e.logonCalls.get()==0,"Explicit Guard started approval polling before code")
  v(!t.a.submitDeviceConfirmation(true)&&!t.a.submitDeviceConfirmation(false),"Explicit Guard accepted an approval-mode action")
  v(t.a.submit2FACode(" ABCDE "),"Explicit Guard rejected a valid code submission");completed(t,job)
  v(t.e.lastGuardType==expected&&t.e.lastGuardCode=="ABCDE","Guard request did not use selected type and normalized code")
  v(t.e.guardCalls.get()==1&&t.e.guardDuringPoll.get()==0&&t.e.maxPolls.get()==1,"Guard request overlapped approval polling or duplicated transport")
 }}
 for((label,allowed) in listOf(
  "none_only" to listOf(NONE),
  "none_before_device" to listOf(NONE,MOBILE,DEVICE),
  "none_after_device" to listOf(DEVICE,NONE)
 ))case("explicit_guard_accepts_no_guard_$label") {modeApi();fixture {t->
  t.e.confirmations=allowed;t.e.phoneApproved=true;completed(t,login(t,"GUARD"));v(t.e.guardCalls.get()==0,"No-guard Guard mode submitted code");v(t.e.polls.get()==1,"No-guard Guard mode did not use immediate poll path")
 }}
 for((label,allowed) in listOf(
  "mobile_only" to listOf(MOBILE),
  "unknown_only" to listOf(EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown),
  "empty" to emptyList()
 )) case("explicit_guard_rejects_unsupported_$label") {modeApi();fixture {t->
  t.e.confirmations=allowed;t.e.phoneApproved=true;val job=login(t,"GUARD");withTimeout(900){job.join()}
  v(t.a.authState.value is AuthState.Error,"Explicit Guard did not reject unsupported confirmations")
  v(t.e.polls.get()==0&&t.e.guardCalls.get()==0&&t.e.logonCalls.get()==0,"Unsupported Guard silently selected approval mode")
  v(!t.s.hasSession(),"Unsupported Guard persisted a session");v(!t.a.submitDeviceConfirmation(true),"Unsupported Guard left an approval choice")
 }}
 case("fallback_waits_for_cancelled_sdk_child_cleanup_before_guard_and_new_poll") {fixture {t->
  t.e.pollDelay=5000;t.e.blockCancelledPollCleanup=true;val job=login(t);waiting(t)
  eventually("No SDK poll worker to cancel"){t.e.activePolls.get()==1}
  try {
   v(t.a.submitDeviceConfirmation(false),"Code fallback rejected")
   eventually("Cancelled SDK child did not enter delayed cleanup"){t.e.cleanupStarted.get()==1}
   delay(40)
   v(t.a.authState.value !is AuthState.WaitingFor2FA,"Code challenge exposed before cancelled SDK child completed cleanup")
   v(t.e.activePolls.get()==1&&t.e.cleanupFinished.get()==0,"Delayed SDK cleanup fixture did not stay active")
   v(t.e.guardCalls.get()==0&&t.e.polls.get()==1,"Guard/new poll started while old SDK child was cleaning up")
  } finally {t.e.cleanupRelease.complete(Unit)}
  eventually("Code challenge missing after SDK child cleanup"){t.a.authState.value is AuthState.WaitingFor2FA}
  v(t.e.cleanupFinished.get()==1&&t.e.activePolls.get()==0,"Fallback did not await SDK worker cleanup")
  t.e.pollDelay=15;v(t.a.submit2FACode("ABCDE"),"Guard code rejected after cleanup");completed(t,job)
  v(t.e.guardDuringPoll.get()==0&&t.e.maxPolls.get()==1,"Fallback overlapped SDK workers")
 }}
 case("cancel_waits_for_delayed_sdk_child_cleanup_then_retry_has_single_poll") {fixture {t->
  t.e.pollDelay=5000;t.e.blockCancelledPollCleanup=true;val first=login(t);waiting(t)
  eventually("No SDK poll worker to cancel"){t.e.activePolls.get()==1}
  try {
   t.a.cancelLogin();eventually("Cancellation did not reach SDK worker cleanup"){t.e.cleanupStarted.get()==1}
   delay(30);v(!first.isCompleted,"Login job completed before owned SDK child finished cleanup")
   v(!t.s.hasSession()&&t.e.logonCalls.get()==0,"Cancelled SDK child authenticated during cleanup")
  } finally {t.e.cleanupRelease.complete(Unit)}
  withTimeout(900){first.join()};v(t.e.activePolls.get()==0&&t.e.cleanupFinished.get()==1,"Cancelled SDK child cleanup leaked")
  t.e.pollDelay=15;t.e.phoneApproved=true;completed(t,login(t));v(t.e.maxPolls.get()==1,"Retry overlapped cancelled SDK child")
 }}
 if("--include-background-cancel-cases" in args){
  case("foreground_cancel_mobile_poll_preserves_existing_saved_bytes") {fixture {t->
   val job=login(t);waiting(t);eventually("Poll not started"){t.e.activePolls.get()==1}
   t.s.username="old-synthetic";t.s.refreshToken="old-synthetic-refresh";t.s.steamId=76561198000000009L
   var cancelWaiting=0
   v(t.a.cancelPendingLogin{cancelWaiting++;job.cancel()},"Pending mobile login cancellation rejected")
   withTimeout(900){job.join()};eventually("Cancel leaked poll"){t.e.activePolls.get()==0}
   v(cancelWaiting==1,"Queued job not cancelled exactly once")
   v(t.s.username=="old-synthetic"&&t.s.refreshToken=="old-synthetic-refresh"&&t.s.steamId==76561198000000009L,"Lifetime cancellation changed saved token/identity")
   v(t.a.authState.value is AuthState.Idle&&!t.m.isLoggedIn,"Cancelled login remains active")
  }}
  case("foreground_cancel_during_logon_rejects_late_success") {fixture {t->
   t.e.phoneApproved=true;t.e.holdLogon=true;val job=login(t)
   eventually("Pending token logon not reached"){t.a.authState.value is AuthState.LoggingIn}
   v(t.a.cancelPendingLogin{job.cancel()},"Pending logon cancellation rejected");withTimeout(900){job.join()}
   t.m.callbackMgr.emit(LoggedOnCallback());delay(15)
   v(!t.s.hasSession()&&!t.m.isLoggedIn,"Late cancelled success stored a session")
   v(t.a.authState.value is AuthState.Idle,"Late callback resurrected cancelled auth")
  }}
  case("foreground_cancel_after_success_preserves_live_session") {fixture {t->
   t.e.phoneApproved=true;val job=login(t);completed(t,job);var cancelled=0
   v(!t.a.cancelPendingLogin{cancelled++;job.cancel()},"Completed logon incorrectly cancelled")
   v(cancelled==0,"Success-winning cancellation called waiting-job cancellation")
   v(t.a.authState.value is AuthState.LoggedIn&&t.m.isLoggedIn,"Success-winning cancellation disconnected account")
   v(t.s.refreshToken=="synthetic-refresh"&&t.s.accessToken=="synthetic-access","Success-winning cancellation changed saved tokens")
  }}
  case("coordinator_cancel_before_queued_begin_revokes_job") {
   val c=AuthAttemptCoordinator();val job=Job();var waiting=0
   val result=c.cancelPending({true},{waiting++;job.cancel()})
   v(result!=null&&result.attempt==null,"No active token prevented queued-job cancellation")
   v(waiting==1&&!job.isActive,"Queued job not invalidated")
   v(c.tryBegin(AuthAttemptKind.CREDENTIALS,job)==null,"Cancelled queued job began authentication")
  }
  case("coordinator_success_commit_wins_cancel_race") {
   val c=AuthAttemptCoordinator();val job=Job();val token=c.tryBegin(AuthAttemptKind.CREDENTIALS,job)!!
   val entered=java.util.concurrent.CountDownLatch(1);val release=java.util.concurrent.CountDownLatch(1);val trying=java.util.concurrent.CountDownLatch(1)
   val cancelled=java.util.concurrent.atomic.AtomicInteger();val result=java.util.concurrent.atomic.AtomicReference<AuthAttemptCancellation?>();var logged=false
   val success=Thread{c.runIfActive(token.id){logged=true;entered.countDown();check(release.await(2,java.util.concurrent.TimeUnit.SECONDS))}}
   val cancellation=Thread{trying.countDown();result.set(c.cancelPending({!logged},{cancelled.incrementAndGet();job.cancel()}))}
   try{success.start();v(entered.await(2,java.util.concurrent.TimeUnit.SECONDS),"Success did not enter coordinator gate");cancellation.start();v(trying.await(2,java.util.concurrent.TimeUnit.SECONDS),"Concurrent cancellation not requested")}
   finally{release.countDown()}
   success.join(2000);cancellation.join(2000)
   v(!success.isAlive&&!cancellation.isAlive,"Success/cancel race did not terminate")
   v(result.get()==null&&cancelled.get()==0,"Cancellation crossed committed-success gate")
   v(c.isActive(token.id)&&job.isActive,"Successful attempt/job was invalidated");job.cancel()
  }
  case("coordinator_cancel_wins_before_late_success_commit") {
   val c=AuthAttemptCoordinator();val job=Job();val token=c.tryBegin(AuthAttemptKind.CREDENTIALS,job)!!
   val result=c.cancelPending({true},{job.cancel()});var committed=false
   v(result?.attempt==token,"Cancel did not return owned pending attempt")
   v(!c.runIfActive(token.id){committed=true}&&!committed,"Cancelled attempt committed late success")
   v(!job.isActive&&c.activeAttempt()==null,"Cancelled token/job still active")
  }
 }
 val ok=results.all{it.ok}
 println("{\"ok\":"+ok+",\"assertions\":"+assertions+",\"cases\":["+results.joinToString(","){"{\"name\":"+q(it.name)+",\"ok\":"+it.ok+",\"assertions\":"+it.assertions+",\"message\":"+q(it.message)+"}"}+"]}")
 if(!ok)kotlin.system.exitProcess(1)
}
'''.replace('import in.','import '+chr(96)+'in'+chr(96)+'.'),
}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=AUTH)
    parser.add_argument('--label',default='current')
    parser.add_argument('--allow-failures',action='store_true')
    parser.add_argument('--include-background-cancel-cases',action='store_true')
    args=parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',args.label):parser.error('Invalid output label')
    output=ROOT/'build/review-harnesses/mobile-approval'/args.label
    generated=output/'src';generated.mkdir(parents=True,exist_ok=True)
    fixtures=[]
    for name,content in FIXTURES.items():
        target=generated/name;target.write_text(content,encoding='utf8');fixtures.append(target)
    compiler=[shared.existing(*c) for c in shared.COMPILER]
    runtime=[compiler[1],compiler[5],compiler[6]]
    actual=[args.source.resolve(),COORDINATOR]
    inputs=[{'path':str(p),'sha256':shared.sha256(p)} for p in actual]
    jar=output/'actual-authenticator-review.jar'
    cmd=[str(shared.JDK/'bin/java.exe'),'-Xmx1g','-cp',os.pathsep.join(map(str,compiler)),
         'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler','-jvm-target','11','-no-stdlib','-no-reflect',
         '-module-name','cinderbox_mobile_approval_review','-classpath',os.pathsep.join(map(str,runtime)),
         '-d',str(jar),*map(str,actual),*map(str,fixtures)]
    compiled=shared.command(cmd,output/'compile.log')
    report={'ok':False,'source':inputs,'compile_exit_code':compiled.returncode,'compile_command':cmd,
            'fixtures':[{'path':str(p),'sha256':shared.sha256(p)} for p in fixtures],
            'compiler':[{'path':str(p),'sha256':shared.sha256(p)} for p in compiler],
            'runner_sha256':shared.sha256(Path(__file__)),'shared_helper_sha256':shared.sha256(Path(shared.__file__)),
            'actual_full_authenticator_source':True,'actual_coordinator_source':True,'real_coroutines':'1.10.2',
            'real_steam':False,'real_network':False,'android_device':False,'fake_steam_sdk':True,'fake_store':True,
            'scope':'Public password login through actual production authenticator to actual token logon callback handler; synthetic SDK sessions/callbacks, Android connectivity and in-memory store',
            'timeout_scope':'Short actual coroutine outer deadline; production full five-minute duration not exercised',
            'background_cancel_cases':args.include_background_cancel_cases,
            'persistence_scope':'Actual token/identity assignment branch runs against an in-memory fake; no Android Keystore or disk durability claim'}
    if compiled.returncode==0:
        for item in inputs:
            if shared.sha256(item['path'])!=item['sha256']:raise RuntimeError('Production source changed during compile; rerun')
        run=[str(shared.JDK/'bin/java.exe'),'-cp',os.pathsep.join(map(str,[jar,*runtime])),'review.HarnessKt']
        if args.include_background_cancel_cases:run.append('--include-background-cancel-cases')
        ran=shared.command(run,output/'run.log',timeout=45)
        report.update(run_command=run,run_exit_code=ran.returncode,compiled_jar_sha256=shared.sha256(jar))
        lines=[x for x in ran.stdout.splitlines() if x.startswith('{"ok":')]
        if lines:report.update(json.loads(lines[-1]));report['ok']=report['ok'] and ran.returncode==0
        else:report['error']='No structured results; inspect run.log'
    else:report['error']='Compilation failed; inspect compile.log'
    path=output/'result.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+chr(10),encoding='utf8')
    print(json.dumps({'ok':report['ok'],'cases':len(report.get('cases',[])),'assertions':report.get('assertions',0),'failed_cases':[c['name'] for c in report.get('cases',[]) if not c['ok']],'result':str(path)}))
    return 0 if report['ok'] or args.allow_failures else 1
if __name__=='__main__':sys.exit(main())
