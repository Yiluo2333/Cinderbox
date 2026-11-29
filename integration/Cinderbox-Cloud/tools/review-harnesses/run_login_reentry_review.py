"""Compile the real NetworkFacade with synthetic Android/Steam and real coroutines.

No network, real sessions, APK build or Android device is used. All generated
fixtures, compiler logs and results stay in build/review-harnesses/login-reentry.
--source permits the same fixture to audit an archived pre-fix facade.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / 'cloud-network'
CACHE = ROOT.parent / '.tools/gradle-cache/caches/modules-2/files-2.1'
JDK = ROOT.parent / '.tools/jdk-17.0.21.1+2'
FACADE = MODULE / 'src/main/kotlin/com/sync/cinderbox/cloud/network/NetworkFacade.kt'
COMPILER = [
    ('org.jetbrains.kotlin', 'kotlin-compiler-embeddable', '2.2.21'),
    ('org.jetbrains.kotlin', 'kotlin-stdlib', '2.2.21'),
    ('org.jetbrains.kotlin', 'kotlin-script-runtime', '2.2.21'),
    ('org.jetbrains.kotlin', 'kotlin-daemon-embeddable', '2.2.21'),
    ('org.jetbrains.kotlin', 'kotlin-reflect', '1.6.10'),
    ('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm', '1.10.2'),
    ('org.jetbrains', 'annotations', '23.0.0'),
]
FIXTURES = {
'Context.kt': r'''package android.content
class Context(val env: review.Env) { val applicationContext: Context get() = this }
''',
'Looper.kt': r'''package android.os
class Looper private constructor() { companion object {
    private val main = Looper()
    @JvmStatic fun getMainLooper(): Looper = main
    @JvmStatic fun myLooper(): Looper? = null
} }
''',
'Crypto.kt': r'''package `in`.dragonbra.javasteam.util.crypto
object CryptoHelper { const val SEC_PROV = "FACADE_TEST_ONLY" }
''',
'Core.kt': r'''package com.sync.cinderbox.cloud.core
data class RemoteFile(val path: String, val sha1: String, val size: Long, val timestamp: Long)
interface RemoteStore {
    fun list(): Map<String, RemoteFile>
    fun download(path: String): ByteArray
    fun upload(path: String, bytes: ByteArray)
}
''',
'Http.kt': r'''package okhttp3
import android.content.Context
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
object OkHttp { fun initialize(context: Context) {} }
class OkHttpClient {
    val dispatcher = Dispatcher()
    val connectionPool = ConnectionPool()
    class Dispatcher { val executorService = Executors.newSingleThreadExecutor() }
    class ConnectionPool { fun evictAll() {} }
    class Builder {
        fun connectTimeout(value: Long, unit: TimeUnit) = this
        fun readTimeout(value: Long, unit: TimeUnit) = this
        fun writeTimeout(value: Long, unit: TimeUnit) = this
        fun callTimeout(value: Long, unit: TimeUnit) = this
        fun build() = OkHttpClient()
    }
}
''',
'Steam.kt': r'''package com.sync.cinderbox.cloud.network.steam
import android.content.Context
import com.sync.cinderbox.cloud.network.CloudFile
import java.io.File
import java.util.concurrent.atomic.AtomicReference
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import okhttp3.OkHttpClient
import review.*
enum class AuthAttemptKind { RESUME_SESSION, CREDENTIALS, QR }
enum class CredentialConfirmationMode { AUTO, APPROVE, GUARD }
sealed class AuthState {
    data object Idle : AuthState()
    data object LoggedIn : AuthState()
    data object Connecting : AuthState()
    data object Authenticating : AuthState()
    data object LoggingIn : AuthState()
    data class WaitingForDeviceConfirmation(val canUseCode: Boolean) : AuthState()
    data class WaitingFor2FA(val is2FACode: Boolean, val previousCodeWasIncorrect: Boolean) : AuthState()
    data class WaitingForQRScan(val challengeUrl: String) : AuthState()
    data class Error(val message: String) : AuthState()
}
class SteamSessionStore(context: Context, isolatedStateRoot: File) {
    val env = context.env
    @Volatile var steamId = if (env.seed) STEAM_ID else 0L
    @Volatile var username: String? = if (env.seed) "synthetic-account" else null
    @Volatile var saved = env.seed
    init { env.store = this }
    fun hasSession() = saved
}
class SteamClientManager(context: Context, val store: SteamSessionStore) {
    val env = store.env
    @Volatile var isLoggedIn = false
    init { env.manager = this }
}
class SteamAuthenticator(context: Context, private val manager: SteamClientManager, private val store: SteamSessionStore) {
    private val env = store.env
    val authState = MutableStateFlow<AuthState>(AuthState.Idle)
    private val activeJob = AtomicReference<Job?>(null)
    init { env.auth = this }
    suspend fun login(username: String, password: String, confirmationMode: CredentialConfirmationMode = CredentialConfirmationMode.AUTO) {
        env.credentialModes.add(confirmationMode.name); env.credentialUsernames.add(username); env.credentialPasswords.add(password)
        attempt("CREDENTIALS")
    }
    suspend fun loginWithQR() = attempt("QR")
    suspend fun loginWithSavedSession() = attempt("RESUME_SESSION")
    private suspend fun attempt(kind: String) {
        val p = env.plans.poll() ?: error("No planned synthetic authentication")
        check(p.kind == kind) { "Expected " + p.kind + "; received " + kind }
        val job = currentCoroutineContext()[Job]!!
        activeJob.set(job)
        val n = env.active.incrementAndGet()
        env.maxActive.updateAndGet { old -> maxOf(old, n) }
        env.starts.add(kind); env.events.add("start:" + p.id)
        manager.isLoggedIn = false
        authState.value = p.phase ?: if (kind == "QR") AuthState.WaitingForQRScan("synthetic-fixture://" + p.id) else AuthState.Connecting
        p.started.complete(Unit)
        var success = false
        try {
            when (p.outcome) {
                "TIMEOUT" -> withTimeout(5L) { awaitCancellation() }
                "ERROR" -> throw IllegalStateException("Synthetic authentication failure")
                "STATE_ERROR" -> { authState.value = AuthState.Error("Synthetic rejected login"); return }
                else -> p.release.await()
            }
            currentCoroutineContext().ensureActive()
            store.steamId = STEAM_ID; store.username = "synthetic-account"; store.saved = true
            manager.isLoggedIn = true; authState.value = AuthState.LoggedIn
            success = true; p.loggedIn.complete(Unit)
        } finally {
            p.cleanupEntered.complete(Unit)
            withContext(NonCancellable) {
                p.cleanupRelease.await()
                if (job.isCancelled && !success) authState.value = AuthState.Idle
                env.events.add("cleanup:" + p.id); env.active.decrementAndGet()
                activeJob.compareAndSet(job, null); p.finished.complete(Unit)
            }
        }
    }
    fun submit2FACode(code: String): Boolean {
        if (authState.value !is AuthState.WaitingFor2FA) return false
        env.codes.incrementAndGet(); return true
    }
    fun submitDeviceConfirmation(approved: Boolean): Boolean {
        if (authState.value !is AuthState.WaitingForDeviceConfirmation) return false
        env.approvals.add(approved); return true
    }
    fun cancelLogin() {
        env.cancels.incrementAndGet(); activeJob.get()?.cancel()
        manager.isLoggedIn = false; authState.value = AuthState.Idle
    }
    fun cancelPendingLogin(cancelWaiting: () -> Unit): Boolean {
        if (authState.value is AuthState.LoggedIn) return false
        cancelWaiting(); cancelLogin(); return true
    }
    fun logout() {
        env.logouts.incrementAndGet(); cancelLogin()
        store.saved = false; store.steamId = 0L; store.username = null
    }
    fun destroy() { cancelLogin() }
}
class SteamCloudService(private val manager: SteamClientManager, http: OkHttpClient) {
    suspend fun list(): List<CloudFile> {
        val e = manager.env; e.lists.incrementAndGet()
        val p = e.transfers.poll()
        if (p != null) {
            p.started.complete(Unit); p.release.await()
            if (p.fail) throw IllegalStateException("Synthetic transfer failure")
        }
        return emptyList()
    }
    suspend fun download(path: String, expected: CloudFile): ByteArray = byteArrayOf()
    suspend fun upload(path: String, bytes: ByteArray) {}
}
''',
'Harness.kt': r'''package review
import android.content.Context
import com.sync.cinderbox.cloud.network.NetworkFacade
import com.sync.cinderbox.cloud.network.steam.*
import java.io.File
import java.security.Provider
import java.security.Security
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.*
const val STEAM_ID = 76561198000000001L
class Plan(val id: String, val kind: String, val phase: AuthState? = null,
           val blockCleanup: Boolean = false, val outcome: String = "SUCCESS") {
    val started = CompletableDeferred<Unit>(); val release = CompletableDeferred<Unit>()
    val loggedIn = CompletableDeferred<Unit>(); val cleanupEntered = CompletableDeferred<Unit>()
    val cleanupRelease = CompletableDeferred<Unit>().also { if (!blockCleanup) it.complete(Unit) }
    val finished = CompletableDeferred<Unit>()
}
class Transfer(val fail: Boolean = false) {
    val started = CompletableDeferred<Unit>(); val release = CompletableDeferred<Unit>()
}
class Env(val seed: Boolean = false) {
    val plans = ConcurrentLinkedQueue<Plan>(); val allPlans = CopyOnWriteArrayList<Plan>()
    val transfers = ConcurrentLinkedQueue<Transfer>(); val allTransfers = CopyOnWriteArrayList<Transfer>()
    val starts = CopyOnWriteArrayList<String>(); val events = CopyOnWriteArrayList<String>()
    val active = AtomicInteger(); val maxActive = AtomicInteger(); val cancels = AtomicInteger()
    val logouts = AtomicInteger(); val codes = AtomicInteger(); val lists = AtomicInteger()
    val approvals = CopyOnWriteArrayList<Boolean>()
    val credentialModes = CopyOnWriteArrayList<String>()
    val credentialUsernames = CopyOnWriteArrayList<String>(); val credentialPasswords = CopyOnWriteArrayList<String>()
    lateinit var store: SteamSessionStore; lateinit var manager: SteamClientManager; lateinit var auth: SteamAuthenticator
    fun plan(p: Plan) = p.also { plans.add(it); allPlans.add(it) }
    fun transfer(p: Transfer) = p.also { transfers.add(it); allTransfers.add(it) }
}
class Recorder : NetworkFacade.Listener {
    val states = CopyOnWriteArrayList<String>(); val accounts = CopyOnWriteArrayList<String>()
    val guards = CopyOnWriteArrayList<String>(); val qr = CopyOnWriteArrayList<String>(); val errors = CopyOnWriteArrayList<String>()
    override fun onState(state: String, message: String) { states.add(state) }
    override fun onAuth(steamId: String, accountName: String) { accounts.add(steamId) }
    override fun onGuard(kind: String, detail: String) { guards.add(kind) }
    override fun onQr(url: String) { qr.add(url) }
    override fun onError(code: String, message: String) { errors.add(code) }
}
class Fixture(seed: Boolean = false) {
    val e = Env(seed); val r = Recorder()
    val f = NetworkFacade(Context(e), File("synthetic-no-disk-state"), r)
    suspend fun dispose() {
        e.allPlans.forEach { it.release.complete(Unit); it.cleanupRelease.complete(Unit) }
        e.allTransfers.forEach { it.release.complete(Unit) }
        f.close(); eventually { e.active.get() == 0 }
    }
}
data class Result(val name: String, val ok: Boolean, val assertions: Int, val message: String)
private var assertions = 0
private val results = mutableListOf<Result>()
private fun v(value: Boolean, message: String) { assertions++; check(value) { message } }
private suspend fun eventually(predicate: () -> Boolean) = withTimeout(5_000L) { while (!predicate()) delay(2L) }
private suspend fun waitFor(gate: CompletableDeferred<Unit>) = withTimeout(5_000L) { gate.await() }
// Observe completion without racing the listener callback against invokeOnCompletion.
private suspend fun settled(f: NetworkFacade) {
    val jobField = f.javaClass.getDeclaredField("loginJob").also { it.isAccessible = true }
    val lockField = f.javaClass.getDeclaredField("stateLock").also { it.isAccessible = true }
    val lock = lockField.get(f)
    eventually { synchronized(lock) { (jobField.get(f) as Job?)?.isCompleted != false } }
}
private fun refresh(f: NetworkFacade) {
    val method = f.javaClass.methods.singleOrNull { it.name == "refreshLoginQr" && it.parameterCount == 0 }
        ?: error("Facade lacks explicit refreshLoginQr API")
    try { method.invoke(f) } catch (e: java.lang.reflect.InvocationTargetException) { throw e.targetException }
}
private fun rejected(action: () -> Unit): Boolean = try { action(); false } catch (_: IllegalStateException) { true }
private fun explicitCredentials(f: NetworkFacade, mode: String) {
    val method = f.javaClass.methods.singleOrNull { it.name == "login" && it.parameterCount == 3 && it.parameterTypes.all { type -> type == String::class.java } }
        ?: error("Facade lacks explicit credential confirmation method API")
    try { method.invoke(f, " synthetic-user ", " synthetic-password ", mode) }
    catch (error: java.lang.reflect.InvocationTargetException) { throw error.targetException }
}
private suspend fun fixture(seed: Boolean = false, body: suspend (Fixture) -> Unit) {
    val t = Fixture(seed); try { body(t) } finally { t.dispose() }
}
private suspend fun loggedIn(t: Fixture, blocked: Boolean = false): Plan {
    val p = t.e.plan(Plan("login", "QR", blockCleanup = blocked))
    t.f.loginQr(); waitFor(p.started); p.release.complete(Unit); waitFor(p.loggedIn)
    eventually { t.f.isAuthenticated() }; return p
}
private suspend fun case(name: String, body: suspend () -> Unit) {
    val before = assertions
    try { withTimeout(12_000L) { body() }; results.add(Result(name, true, assertions - before, "ok")) }
    catch (e: Throwable) { results.add(Result(name, false, assertions - before, e.javaClass.simpleName + ": " + (e.message ?: "no message"))) }
}
private fun q(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + "\""
fun main(args: Array<String>) = runBlocking {
    Security.addProvider(object : Provider("FACADE_TEST_ONLY", "1.0", "Synthetic facade test provider") {})
    case("saved_session_restore_and_page_open_reuse_attempt") { fixture(true) { t ->
        val p = t.e.plan(Plan("resume", "RESUME_SESSION"))
        t.f.restoreSession(); waitFor(p.started); repeat(8) { t.f.loginQr() }; refresh(t.f)
        v(t.e.starts == listOf("RESUME_SESSION"), "Page open started another restore")
        v(t.e.cancels.get() == 0, "Page open canceled restore"); v(t.f.hasSavedSession(), "Saved session erased")
        v(rejected { t.f.login("synthetic", "not-a-password") }, "Saved session permitted account replacement")
        p.release.complete(Unit); waitFor(p.finished); eventually { t.f.isAuthenticated() }
        v(t.r.errors.isEmpty(), "Resume produced authentication errors")
    } }
    case("qr_reopen_replays_challenge_without_new_login") { fixture { t ->
        val p = t.e.plan(Plan("qr", "QR")); t.f.loginQr(); waitFor(p.started)
        eventually { t.r.qr.isNotEmpty() }; val before = t.r.qr.size; repeat(8) { t.f.loginQr() }
        v(t.r.qr.size >= before + 8, "Reopen did not replay live QR")
        v(t.r.qr.toSet().size == 1, "Reopen changed challenge"); v(t.e.starts.size == 1, "Duplicate QR auth")
        v(t.e.cancels.get() == 0, "Reopen canceled QR")
    } }
    case("qr_refresh_waits_for_cancelled_attempt_cleanup") { fixture { t ->
        val old = t.e.plan(Plan("old", "QR", blockCleanup = true)); val next = t.e.plan(Plan("next", "QR"))
        t.f.loginQr(); waitFor(old.started); refresh(t.f); waitFor(old.cleanupEntered)
        val overlap = withTimeoutOrNull(120L) { next.started.await(); true } ?: false
        v(!overlap, "Replacement bypassed old cleanup"); old.cleanupRelease.complete(Unit); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "Auth attempts overlapped")
        v(t.e.events.indexOf("cleanup:old") < t.e.events.indexOf("start:next"), "Cleanup order broken")
        val before = t.r.qr.size; t.f.loginQr(); v(t.r.qr.size > before, "Old completion cleared replacement job")
        v(t.e.starts.size == 2, "Reopen after refresh duplicated auth")
    } }
    case("rapid_refresh_keeps_only_latest_waiter") { fixture { t ->
        val old = t.e.plan(Plan("rapid-old", "QR", blockCleanup = true)); val next = t.e.plan(Plan("rapid-next", "QR"))
        t.f.loginQr(); waitFor(old.started); repeat(24) { refresh(t.f) }; waitFor(old.cleanupEntered)
        v(t.e.starts.size == 1, "Refresh bypassed cleanup"); old.cleanupRelease.complete(Unit); waitFor(next.started)
        t.f.loginQr(); v(t.e.maxActive.get() == 1, "Rapid refresh overlapped auth")
        v(t.e.starts.size == 2, "Canceled waiters started obsolete auth"); v(t.r.errors.isEmpty(), "Refresh reported login errors")
    } }
    case("qr_to_password_waits_for_cleanup") { fixture { t ->
        val old = t.e.plan(Plan("qr-old", "QR", blockCleanup = true))
        val next = t.e.plan(Plan("password", "CREDENTIALS", AuthState.WaitingFor2FA(true, false)))
        t.f.loginQr(); waitFor(old.started); t.f.login("synthetic", "not-a-password"); waitFor(old.cleanupEntered)
        val overlap = withTimeoutOrNull(120L) { next.started.await(); true } ?: false
        v(!overlap, "Password bypassed QR cleanup"); old.cleanupRelease.complete(Unit); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "QR and password overlapped"); eventually { "DEVICE_CODE" in t.r.guards }
        v(t.f.submitGuard("000000"), "Guard blocked during auth"); v(t.e.codes.get() == 1, "Guard not forwarded")
    } }
    case("password_guard_survives_default_page_reopen") { fixture { t ->
        val p = t.e.plan(Plan("guard-reopen", "CREDENTIALS", AuthState.WaitingFor2FA(false, true)))
        t.f.login("synthetic", "not-a-password"); waitFor(p.started); eventually { "EMAIL_CODE" in t.r.guards }
        val before = t.r.guards.size; t.f.loginQr(); v(t.r.guards.size > before, "Reopen did not replay Guard")
        v(t.e.starts == listOf("CREDENTIALS"), "Reopen replaced password auth")
        v(!p.cleanupEntered.isCompleted, "Reopen canceled password auth"); v(t.f.submitGuard("000000"), "Reopened Guard blocked")
    } }
    case("guard_device_and_code_callbacks_remain_usable") { fixture { t ->
        val p = t.e.plan(Plan("device", "CREDENTIALS", AuthState.WaitingForDeviceConfirmation(true)))
        t.f.login("synthetic", "not-a-password"); waitFor(p.started); eventually { "DEVICE_CONFIRMATION" in t.r.guards }
        v(t.f.isBusy(), "Pending Guard not busy"); v(t.f.approveDevice(true), "Code fallback blocked")
        v(t.f.approveDevice(false), "Mobile approval blocked"); v(t.e.approvals == listOf(false, true), "Approval flag translation changed")
        t.e.auth.authState.value = AuthState.WaitingFor2FA(true, true); eventually { "DEVICE_CODE" in t.r.guards }
        v(t.f.submitGuard("000000"), "Device code blocked"); p.release.complete(Unit); waitFor(p.finished)
        eventually { t.f.isAuthenticated() }; v(t.r.accounts.last() == STEAM_ID.toString(), "Guard completion identity missing")
    } }
    case("cancel_then_reopen_preserves_session_and_serialization") { fixture(true) { t ->
        val old = t.e.plan(Plan("cancel-old", "RESUME_SESSION", blockCleanup = true))
        val next = t.e.plan(Plan("cancel-next", "RESUME_SESSION"))
        t.f.restoreSession(); waitFor(old.started); t.f.cancelLogin(); waitFor(old.cleanupEntered)
        v(t.f.hasSavedSession(), "Cancel erased saved session"); v(t.e.logouts.get() == 0, "Cancel used logout")
        t.f.loginQr(); val overlap = withTimeoutOrNull(120L) { next.started.await(); true } ?: false
        v(!overlap, "Cancel/reopen bypassed cleanup"); old.cleanupRelease.complete(Unit); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "Cancel/reopen overlapped auth")
    } }
    case("authenticated_page_open_replays_account_without_login") { fixture { t ->
        val p = loggedIn(t); waitFor(p.finished); val before = t.r.accounts.size
        t.f.loginQr(); refresh(t.f); t.f.restoreSession(); v(t.r.accounts.size >= before + 3, "Identity not replayed")
        v(t.e.starts.size == 1, "Authenticated reopen restarted login")
        v(rejected { t.f.login("other", "not-a-password") }, "Account replaced without logout"); v(t.e.logouts.get() == 0, "Reopen logged out")
    } }
    case("authenticated_transfer_during_harmless_login_cleanup") { fixture { t ->
        val p = loggedIn(t, true); waitFor(p.cleanupEntered); v(t.e.active.get() == 1, "Fixture cleanup not retained")
        v(t.f.listFarmFiles().isEmpty(), "Transfer blocked by harmless auth cleanup"); v(t.e.lists.get() == 1, "Transfer did not reach service")
        p.cleanupRelease.complete(Unit); waitFor(p.finished)
    } }
    case("active_transfer_fences_account_mutation_and_releases") { fixture { t ->
        val auth = loggedIn(t); waitFor(auth.finished); val transfer = t.e.transfer(Transfer())
        val executor = Executors.newSingleThreadExecutor(); val future = executor.submit<List<*>> { t.f.listFarmFiles() }
        try {
            waitFor(transfer.started); v(t.f.isBusy(), "Transfer not busy")
            v(rejected { t.f.login("other", "not-a-password") }, "Login changed account during transfer")
            v(rejected { t.f.cancelLogin() }, "Cancel disconnected transfer"); v(rejected { t.f.logout() }, "Logout changed account during transfer")
            v(rejected { t.f.close() }, "Close interrupted transfer"); t.f.loginQr(); v(t.e.logouts.get() == 0, "Fence cleared session")
            transfer.release.complete(Unit); v(future.get(5, TimeUnit.SECONDS).isEmpty(), "Transfer failed after rejected mutation")
        } finally {
            transfer.release.complete(Unit)
            try { future.get(5, TimeUnit.SECONDS) } finally { executor.shutdownNow() }
        }
        eventually { !t.f.isBusy() }; t.f.logout(); v(!t.f.hasSavedSession(), "Logout failed after transfer")
    } }
    case("failed_transfer_does_not_leak_busy_counter") { fixture { t ->
        val auth = loggedIn(t); waitFor(auth.finished); val transfer = t.e.transfer(Transfer(true)); transfer.release.complete(Unit)
        v(rejected { t.f.listFarmFiles() }, "Transfer error not surfaced"); v(!t.f.isBusy(), "Transfer failure leaked busy")
        v(t.f.listFarmFiles().isEmpty(), "Next transfer blocked"); t.f.logout(); v(!t.f.hasSavedSession(), "Logout blocked after failure")
    } }
    case("auth_exception_releases_attempt_for_retry") { fixture { t ->
        val p = t.e.plan(Plan("error", "QR", outcome = "ERROR")); t.f.loginQr(); waitFor(p.finished)
        eventually { "LOGIN_FAILED" in t.r.errors }; settled(t.f)
        val next = t.e.plan(Plan("error-retry", "QR")); t.f.loginQr(); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "Exception retry overlapped"); v(t.e.starts.size == 2, "Exception prevented retry")
    } }
    case("auth_timeout_callback_and_retry") { fixture { t ->
        val p = t.e.plan(Plan("timeout", "QR", outcome = "TIMEOUT")); t.f.loginQr(); waitFor(p.finished)
        eventually { "LOGIN_TIMEOUT" in t.r.errors }; settled(t.f)
        val next = t.e.plan(Plan("timeout-retry", "QR")); t.f.loginQr(); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "Timeout retry overlapped"); v(t.e.starts.size == 2, "Timeout prevented retry")
    } }
    case("auth_error_state_callback_and_retry") { fixture { t ->
        val p = t.e.plan(Plan("state-error", "QR", outcome = "STATE_ERROR")); t.f.loginQr(); waitFor(p.finished)
        eventually { "AUTH_FAILED" in t.r.errors }; settled(t.f)
        v(!t.f.isAuthenticated(), "Rejected login remained authenticated")
        val next = t.e.plan(Plan("state-retry", "QR")); t.f.loginQr(); waitFor(next.started)
        v(t.e.maxActive.get() == 1, "Error retry overlapped")
    } }
    if ("--include-mode-cases" in args) {
        for ((method, expected) in listOf("approve" to "APPROVE", "guard" to "GUARD")) {
            case("explicit_credential_method_" + method + "_reaches_authenticator") { fixture { t ->
                val p = t.e.plan(Plan("mode-" + method, "CREDENTIALS"))
                explicitCredentials(t.f, method); waitFor(p.started)
                v(t.e.credentialModes == listOf(expected), "Facade forwarded the wrong explicit mode")
                v(t.e.credentialUsernames == listOf("synthetic-user"), "Facade did not trim username")
                v(t.e.credentialPasswords == listOf(" synthetic-password "), "Facade altered password bytes")
                p.release.complete(Unit); waitFor(p.finished); eventually { t.f.isAuthenticated() }
                v(t.e.maxActive.get() == 1 && t.e.starts == listOf("CREDENTIALS"), "Explicit mode started overlapping authentication")
            } }
        }
        case("legacy_two_argument_credentials_remain_auto") { fixture { t ->
            val p = t.e.plan(Plan("mode-auto", "CREDENTIALS"))
            t.f.login("synthetic", "not-a-password"); waitFor(p.started)
            v(t.e.credentialModes == listOf("AUTO"), "Legacy Facade login no longer defaults to AUTO")
        } }
        case("unknown_explicit_method_fails_before_authentication") { fixture { t ->
            val error = runCatching { explicitCredentials(t.f, "unavailable") }.exceptionOrNull()
            v(error is IllegalArgumentException, "Unknown method did not fail with argument error")
            v(t.e.starts.isEmpty() && t.e.credentialModes.isEmpty(), "Unknown method started authentication")
            v(!t.f.isBusy() && t.e.cancels.get() == 0, "Unknown method altered login state")
        } }
    }
    if ("--include-background-cancel-cases" in args) {
        case("background_cancel_active_auth_without_logout") { fixture { t ->
            val p=t.e.plan(Plan("background-cancel","CREDENTIALS",AuthState.WaitingForDeviceConfirmation(false)))
            explicitCredentials(t.f,"approve");waitFor(p.started)
            v(t.f.cancelPendingLogin(),"Foreground lifetime did not cancel pending auth");waitFor(p.finished)
            v(t.e.cancels.get()==1&&t.e.logouts.get()==0,"Foreground cancellation called logout or duplicated cancel")
            v(!t.f.isBusy()&&!t.f.isAuthenticated(),"Cancelled authentication remains busy/authenticated")
            v(!t.f.cancelPendingLogin(),"Ended authentication cancelled twice")
        } }
        case("background_cancel_saved_restore_preserves_token") { fixture(true) { t ->
            val p=t.e.plan(Plan("background-resume","RESUME_SESSION"));t.f.restoreSession();waitFor(p.started)
            v(t.f.cancelPendingLogin(),"Saved-session pending restore was not cancelled");waitFor(p.finished)
            v(t.f.hasSavedSession()&&t.e.store.steamId==STEAM_ID,"Cancellation erased persisted session identity/token")
            v(t.e.logouts.get()==0,"Cancellation logged out saved session")
        } }
        case("background_cancel_replacement_waiting_cleanup_never_starts") { fixture { t ->
            val old=t.e.plan(Plan("background-old","QR",blockCleanup=true));t.f.loginQr();waitFor(old.started)
            val next=t.e.plan(Plan("background-next","CREDENTIALS"));explicitCredentials(t.f,"approve");waitFor(old.cleanupEntered)
            v(t.f.cancelPendingLogin(),"Queued replacement cancellation declined")
            old.cleanupRelease.complete(Unit);waitFor(old.finished);settled(t.f);delay(25)
            v(!next.started.isCompleted,"Cancelled replacement began after old cleanup")
            v(t.e.starts==listOf("QR"),"Cancelled replacement crossed auth boundary")
            v(t.e.logouts.get()==0,"Queued cancellation logged out")
        } }
        case("background_cancel_cannot_disconnect_just_completed_session") { fixture { t ->
            val p=loggedIn(t,true);waitFor(p.cleanupEntered)
            v(!t.f.cancelPendingLogin(),"Completed login was cancelled during coroutine cleanup")
            v(t.f.isAuthenticated()&&t.f.hasSavedSession(),"Completed session disconnected or token lost")
            v(t.e.cancels.get()==0&&t.e.logouts.get()==0,"Successful login unexpectedly cancelled/logged out")
            p.cleanupRelease.complete(Unit);waitFor(p.finished)
        } }
        case("background_cancel_during_disconnected_transfer_is_safe_noop") { fixture { t ->
            val p=loggedIn(t);waitFor(p.finished);val transfer=t.e.transfer(Transfer())
            val executor=Executors.newSingleThreadExecutor();val future=executor.submit<List<*>>{t.f.listFarmFiles()}
            try {
                waitFor(transfer.started);t.e.manager.isLoggedIn=false;t.e.auth.authState.value=AuthState.Idle
                v(!t.f.cancelPendingLogin(),"Lifetime cancelled an active disconnected transfer")
                v(t.e.cancels.get()==0&&t.e.logouts.get()==0,"Transfer cancellation affected auth/session")
                v(t.f.hasSavedSession(),"Disconnected transfer cancellation erased session")
            } finally {transfer.release.complete(Unit);runCatching{future.get(5,TimeUnit.SECONDS)};executor.shutdownNow()}
        } }
        case("background_cancel_idle_is_safe_noop") { fixture(true) { t ->
            v(!t.f.cancelPendingLogin(),"Idle session treated as active auth")
            v(t.f.hasSavedSession()&&t.e.cancels.get()==0&&t.e.logouts.get()==0,"Idle cancellation changed saved session")
        } }
    }
    if (args.contains("--include-pending-challenge-cases")) {
        for ((name, phase) in listOf(
            "approve" to AuthState.WaitingForDeviceConfirmation(false),
            "device_guard" to AuthState.WaitingFor2FA(true, true),
            "email_guard" to AuthState.WaitingFor2FA(false, false),
            "qr" to AuthState.WaitingForQRScan("synthetic-fixture://same-live-challenge")
        )) case("publish_pending_${name}_reuses_exact_challenge_without_authentication") { fixture { t ->
            t.e.auth.authState.value=phase
            eventually { t.r.guards.isNotEmpty() || t.r.qr.isNotEmpty() }
            t.r.states.clear();t.r.guards.clear();t.r.qr.clear();t.r.accounts.clear();t.r.errors.clear()
            val starts=t.e.starts.size;val cancels=t.e.cancels.get()
            repeat(3){t.f.publishPendingLoginState()}
            v(t.r.states.size==3,"Challenge was not published exactly once per subscription")
            v(t.r.accounts.isEmpty()&&t.r.errors.isEmpty(),"Challenge publication authenticated/reported error")
            v(t.e.starts.size==starts&&t.e.cancels.get()==cancels&&t.e.active.get()==0,"Challenge publication started/replaced login")
            if(phase is AuthState.WaitingForQRScan)v(t.r.qr==List(3){phase.challengeUrl},"QR challenge changed")
            else v(t.r.guards.size==3,"Guard challenge not replayed")
        } }
        for ((name, phase) in listOf(
            "idle" to AuthState.Idle,"connecting" to AuthState.Connecting,
            "authenticating" to AuthState.Authenticating,"logging_in" to AuthState.LoggingIn,
            "error" to AuthState.Error("synthetic-error"),"logged_in" to AuthState.LoggedIn
        )) case("publish_pending_${name}_is_noop") { fixture(name=="logged_in") { t ->
            t.e.auth.authState.value=phase
            delay(30)
            t.r.states.clear();t.r.guards.clear();t.r.qr.clear();t.r.accounts.clear();t.r.errors.clear()
            repeat(3){t.f.publishPendingLoginState()}
            v(t.r.states.isEmpty()&&t.r.accounts.isEmpty()&&t.r.guards.isEmpty()&&t.r.qr.isEmpty()&&t.r.errors.isEmpty(),"Non-challenge replay emitted callbacks")
            v(t.e.starts.isEmpty()&&t.e.cancels.get()==0&&t.e.active.get()==0,"Non-challenge replay started/replaced login")
        } }
    }
    val ok = results.all { it.ok }
    println("{\"ok\":" + ok + ",\"assertions\":" + assertions + ",\"cases\":[" + results.joinToString(",") {
        "{\"name\":" + q(it.name) + ",\"ok\":" + it.ok + ",\"assertions\":" + it.assertions + ",\"message\":" + q(it.message) + "}"
    } + "]}")
    if (!ok) kotlin.system.exitProcess(1)
}
''',
}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def existing(group, artifact, version):
    filename = f'{artifact}-{version}.jar'
    candidates = sorted((CACHE / group / artifact / version).glob(f'*/{filename}'))
    fallback = MODULE / '.tooling' / filename
    if fallback.is_file(): candidates.append(fallback)
    if not candidates: raise RuntimeError(f'Missing local dependency {filename}; no download attempted')
    if len({sha256(path) for path in candidates}) != 1: raise RuntimeError(f'Ambiguous local dependency {filename}')
    return candidates[0].resolve()

def command(args, log, timeout=90):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    log.write_text(result.stdout + result.stderr, encoding='utf-8')
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=FACADE)
    parser.add_argument('--label', default='current')
    parser.add_argument('--allow-failures', action='store_true')
    parser.add_argument('--include-mode-cases', action='store_true', help='Add explicit Approve/Guard Facade routing coverage')
    parser.add_argument('--include-background-cancel-cases', action='store_true', help='Add auth-lifetime cancellation and session-preservation coverage')
    parser.add_argument('--include-pending-challenge-cases', action='store_true', help='Check passive in-memory challenge reattachment')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', args.label): parser.error('Invalid output label')
    source = args.source.resolve()
    output = ROOT / 'build/review-harnesses/login-reentry' / args.label
    generated = output / 'src'; generated.mkdir(parents=True, exist_ok=True)
    fixtures = []
    for name, content in FIXTURES.items():
        target = generated / name; target.write_text(content, encoding='utf-8'); fixtures.append(target)
    compiler = [existing(*coordinate) for coordinate in COMPILER]
    runtime = [compiler[1], compiler[5], compiler[6]]
    actual_sources = [source, FACADE.with_name('CloudFile.kt'), FACADE.with_name('CloudBytes.kt')]
    inputs = [{'path': str(path), 'sha256': sha256(path)} for path in actual_sources]
    jar = output / 'actual-facade-review.jar'
    compile_cmd = [str(JDK / 'bin/java.exe'), '-Xmx1g', '-cp', os.pathsep.join(map(str, compiler)),
                   'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler', '-jvm-target', '11', '-no-stdlib', '-no-reflect',
                   '-module-name', 'cinderbox_login_reentry_review', '-classpath', os.pathsep.join(map(str, runtime)),
                   '-d', str(jar), *map(str, actual_sources), *map(str, fixtures)]
    compiled = command(compile_cmd, output / 'compile.log')
    report = {'ok': False, 'source': inputs, 'compile_exit_code': compiled.returncode,
              'fixtures': [{'path': str(path), 'sha256': sha256(path)} for path in fixtures],
              'compiler': [{'path': str(path), 'sha256': sha256(path)} for path in compiler],
              'actual_facade_source': True, 'real_coroutines': '1.10.2', 'real_steam': False,
              'real_network': False, 'android_device': False, 'synthetic_auth_dependencies': True,
              'synthetic_cloud_transfer': True, 'compile_command': compile_cmd,
              'runner_sha256': sha256(Path(__file__)), 'explicit_mode_cases': args.include_mode_cases,
              'background_cancel_cases': args.include_background_cancel_cases,
              'timeout_scope': 'Facade handles a real short coroutine timeout from synthetic auth; production five-minute elapsed deadline not exercised'}
    if compiled.returncode == 0:
        for record in inputs:
            if sha256(record['path']) != record['sha256']: raise RuntimeError('Source changed during compilation; rerun')
        run_cmd = [str(JDK / 'bin/java.exe'), '-cp', os.pathsep.join(map(str, [jar, *runtime])), 'review.HarnessKt']
        if args.include_mode_cases: run_cmd.append('--include-mode-cases')
        if args.include_background_cancel_cases: run_cmd.append('--include-background-cancel-cases')
        if args.include_pending_challenge_cases: run_cmd.append('--include-pending-challenge-cases')
        result = command(run_cmd, output / 'run.log', timeout=60)
        report.update(run_command=run_cmd, run_exit_code=result.returncode, compiled_jar_sha256=sha256(jar))
        lines = [line for line in result.stdout.splitlines() if line.startswith('{"ok":')]
        if lines:
            report.update(json.loads(lines[-1]))
            report['ok'] = bool(report['ok'] and result.returncode == 0)
        else: report['error'] = 'No structured results; inspect run.log'
    else: report['error'] = 'Compilation failed; inspect compile.log'
    target = output / 'result.json'
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'ok': report['ok'], 'cases': len(report.get('cases', [])),
                      'failed_cases': [c['name'] for c in report.get('cases', []) if not c['ok']],
                      'assertions': report.get('assertions', 0), 'result': str(target)}, ensure_ascii=False))
    return 0 if report['ok'] or args.allow_failures else 1

if __name__ == '__main__':
    sys.exit(main())
