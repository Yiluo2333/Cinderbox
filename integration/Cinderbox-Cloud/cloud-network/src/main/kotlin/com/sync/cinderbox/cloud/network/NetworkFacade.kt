package com.sync.cinderbox.cloud.network

import android.content.Context
import android.os.Looper
import com.sync.cinderbox.cloud.core.RemoteFile
import com.sync.cinderbox.cloud.core.RemoteStore
import com.sync.cinderbox.cloud.network.steam.AuthState
import com.sync.cinderbox.cloud.network.steam.AuthAttemptKind
import com.sync.cinderbox.cloud.network.steam.CredentialConfirmationMode
import com.sync.cinderbox.cloud.network.steam.SteamAuthenticator
import com.sync.cinderbox.cloud.network.steam.SteamClientManager
import com.sync.cinderbox.cloud.network.steam.SteamCloudService
import com.sync.cinderbox.cloud.network.steam.SteamSessionStore
import `in`.dragonbra.javasteam.util.crypto.CryptoHelper
import java.io.File
import java.security.Security
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock as withAuthLock
import okhttp3.OkHttpClient

/**
 * Instantiate only in the host's :cloud process. Authentication methods return immediately.
 * Listener calls arrive on worker threads. Cloud methods block and reject the main thread.
 * Passwords are not persisted; refresh tokens use a new app-private Android Keystore slot.
 */
class NetworkFacade(context: Context, isolatedStateRoot: File, private val listener: Listener) : AutoCloseable {
    interface Listener {
        fun onState(state: String, message: String)
        fun onAuth(steamId: String, accountName: String)
        fun onGuard(kind: String, detail: String)
        fun onQr(url: String)
        fun onError(code: String, message: String)
    }

    private val app = context.applicationContext.also {
        okhttp3.OkHttp.initialize(it)
        // Force reflective provider initialization here so missing crypto is a
        // recoverable facade-construction error, not a fatal TCP worker error.
        check(Security.getProvider(CryptoHelper.SEC_PROV) != null) { "Steam encryption provider unavailable" }
    }
    private val store = SteamSessionStore(app, isolatedStateRoot)
    private val manager = SteamClientManager(app, store)
    private val auth = SteamAuthenticator(app, manager, store)
    private val http = OkHttpClient.Builder().connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS).writeTimeout(60, TimeUnit.SECONDS)
        .callTimeout(90, TimeUnit.SECONDS).build()
    private val cloud = SteamCloudService(manager, http)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val stateLock = Any()
    private val networkLock = ReentrantLock()
    // Replacements wait for the preceding attempt's finally/cleanup before starting.
    private val authenticationLock = Mutex()
    @Volatile private var closed = false
    @Volatile private var authenticatedId: String? = null
    @Volatile private var pinnedId: String? = store.steamId.takeIf { it > 0 }?.toString()
    private var loginJob: Job? = null
    private var loginKind: AuthAttemptKind? = null
    private var activeOperations = 0

    init {
        scope.launch {
            auth.authState.collect { state -> publishAuthState(state) }
        }
    }

    private fun publishAuthState(state: AuthState) {
                when (state) {
                    is AuthState.LoggedIn -> {
                        val id = store.steamId.takeIf { it > 0 }?.toString()
                        if (id == null || (pinnedId != null && pinnedId != id)) {
                            authenticatedId = null
                            auth.logout()
                            notify { onError("ACCOUNT_CHANGED", "Steam account differs from the isolated session. Sign out and sign in again.") }
                        } else {
                            pinnedId = id
                            authenticatedId = id
                            notify { onState("LOGGED_IN", "Connected to Steam Cloud") }
                            notify { onAuth(id, store.username ?: "") }
                        }
                    }
                    is AuthState.WaitingForDeviceConfirmation -> {
                        notify { onState("WAITING_GUARD", "Approve this login in Steam or choose a code") }
                        notify { onGuard("DEVICE_CONFIRMATION", "canUseCode=${state.canUseCode}") }
                    }
                    is AuthState.WaitingFor2FA -> {
                        notify { onState("WAITING_GUARD", "Steam Guard code required") }
                        notify { onGuard(if (state.is2FACode) "DEVICE_CODE" else "EMAIL_CODE", "previousCodeWasIncorrect=${state.previousCodeWasIncorrect}") }
                    }
                    is AuthState.WaitingForQRScan -> {
                        notify { onState("WAITING_QR", "Scan with the Steam mobile application") }
                        notify { onQr(state.challengeUrl) }
                    }
                    is AuthState.Error -> {
                        authenticatedId = null
                        notify { onState("ERROR", state.message) }
                        notify { onError("AUTH_FAILED", state.message) }
                    }
                    is AuthState.Idle -> {
                        authenticatedId = null
                        notify { onState("IDLE", if (store.hasSession()) "Cloud session can be restored" else "Sign in to Steam Cloud") }
                    }
                    is AuthState.Connecting -> {
                        authenticatedId = null
                        notify { onState("CONNECTING", "Connecting to Steam") }
                    }
                    is AuthState.Authenticating -> notify { onState("AUTHENTICATING", "Authenticating with Steam") }
                    is AuthState.LoggingIn -> notify { onState("LOGGING_IN", "Opening Steam session") }
                }
    }

    fun getSteamId(): String? = authenticatedId.takeIf {
        !closed && manager.isLoggedIn && auth.authState.value is AuthState.LoggedIn
    }
    fun isAuthenticated(): Boolean = !closed && getSteamId() != null
    fun hasSavedSession(): Boolean = store.hasSession()
    fun isBusy(): Boolean = synchronized(stateLock) {
        activeOperations > 0 || (loginJob?.isActive == true && !isAuthenticated()) || when (auth.authState.value) {
            AuthState.Idle, AuthState.LoggedIn, is AuthState.Error -> false
            else -> true
        }
    }

    fun login(username: String, password: String) {
        require(username.isNotBlank() && password.isNotEmpty()) { "Username and password are required" }
        startLogin(AuthAttemptKind.CREDENTIALS, replace = true) { auth.login(username.trim(), password) }
    }
    fun login(username: String, password: String, confirmationMethod: String) {
        require(username.isNotBlank() && password.isNotEmpty()) { "请输入账号与密码" }
        val mode = when (confirmationMethod) {
            "approve" -> CredentialConfirmationMode.APPROVE
            "guard" -> CredentialConfirmationMode.GUARD
            else -> throw IllegalArgumentException("请选择二维码、Approve 或 Guard 登录方式")
        }
        startLogin(AuthAttemptKind.CREDENTIALS, replace = true) { auth.login(username.trim(), password, mode) }
    }
    /** Opening/reopening the page reuses its live challenge; it is not a new login. */
    fun loginQr() = requestQr(false)
    fun refreshLoginQr() = requestQr(true)
    private fun requestQr(refresh: Boolean) {
        if (store.hasSession()) { restoreSession(); return }
        startLogin(AuthAttemptKind.QR, replace = refresh) { auth.loginWithQR() }
    }
    fun restoreSession() {
        if (isAuthenticated()) { notify { onAuth(getSteamId()!!, store.username ?: "") }; return }
        if (!store.hasSession()) { notify { onState("IDLE", "No isolated cloud session is saved") }; return }
        startLogin(AuthAttemptKind.RESUME_SESSION) { auth.loginWithSavedSession() }
    }
    fun submitGuard(code: String): Boolean = auth.submit2FACode(code)
    /** Reattach a visible page to the existing in-memory challenge without starting a login. */
    fun publishPendingLoginState() {
        when (val state = auth.authState.value) {
            is AuthState.WaitingForDeviceConfirmation,
            is AuthState.WaitingFor2FA,
            is AuthState.WaitingForQRScan -> publishAuthState(state)
            else -> Unit
        }
    }
    /** useCode=true chooses code fallback; false waits for mobile approval. */
    fun approveDevice(useCode: Boolean): Boolean = auth.submitDeviceConfirmation(!useCode)

    fun cancelLogin() = synchronized(stateLock) {
        check(activeOperations == 0) { "Cannot cancel an active cloud transfer" }
        loginJob?.cancel()
        loginJob = null
        loginKind = null
        auth.cancelLogin()
        authenticatedId = null
    }

    /** Foreground-auth lifetime ended. Never interrupt a transfer or a session that just won. */
    fun cancelPendingLogin(): Boolean = synchronized(stateLock) {
        if (closed || activeOperations > 0 || isAuthenticated() || auth.authState.value is AuthState.LoggedIn) return false
        val pending = loginJob?.takeIf { it.isActive } ?: return false
        if (!auth.cancelPendingLogin { pending.cancel() }) return false
        if (loginJob === pending) { loginJob = null; loginKind = null }
        authenticatedId = null
        true
    }

    fun logout() = synchronized(stateLock) {
        check(activeOperations == 0) { "Cannot change accounts during a cloud transfer" }
        loginJob?.cancel()
        loginJob = null
        loginKind = null
        authenticatedId = null
        pinnedId = null
        auth.logout()
    }

    private fun startLogin(kind: AuthAttemptKind, replace: Boolean = false, action: suspend () -> Unit) {
        val job = synchronized(stateLock) {
            check(!closed) { "Cloud network is closed" }
            if (kind != AuthAttemptKind.CREDENTIALS && (isAuthenticated() || auth.authState.value is AuthState.LoggedIn)) {
                publishAuthState(auth.authState.value)
                return
            }
            check(activeOperations == 0) { "正在处理云存档，请等待当前传输完成后再登录" }
            check(!isAuthenticated()) { "如需更换 Steam 账号，请先在更多设置中退出登录" }
            check(kind == AuthAttemptKind.RESUME_SESSION || !store.hasSession()) { "已有保存的 Steam 会话，请先恢复；如需重新登录，请在更多设置中退出 Steam 登录后再试" }
            val preceding = loginJob?.takeUnless { it.isCompleted }
            if (preceding != null && (loginKind == AuthAttemptKind.RESUME_SESSION || kind == AuthAttemptKind.RESUME_SESSION || !replace)) {
                val state = auth.authState.value
                if (state is AuthState.Idle) notify { onState("CONNECTING", "正在准备 Steam 登录，请稍候") }
                else publishAuthState(state)
                return
            }
            preceding?.cancel()
            scope.launch(start = CoroutineStart.LAZY) {
                try { authenticationLock.withAuthLock { withTimeout(5 * 60_000L) { action() } } }
                catch (error: TimeoutCancellationException) { notify { onError("LOGIN_TIMEOUT", "Steam 登录等待超时，请重新获取二维码或重试登录") } }
                catch (error: CancellationException) { throw error }
                catch (error: Exception) { notify { onError("LOGIN_FAILED", "Steam 登录未完成，请重试（${error.javaClass.simpleName}）") } }
            }.also { next ->
                loginJob = next
                loginKind = kind
                next.invokeOnCompletion {
                    synchronized(stateLock) {
                        if (loginJob === next) { loginJob = null; loginKind = null }
                    }
                }
            }
        }
        job.start()
    }

    @Throws(Exception::class)
    fun listFarmFiles(): List<CloudFile> = operation { cloud.list().toList() }

    @Throws(Exception::class)
    fun download(cloudPath: String): ByteArray {
        CloudPaths.requireValid(cloudPath)
        return operation {
            val before = cloud.list().singleOrNull { it.path == cloudPath }
                ?: throw IllegalStateException("Cloud farm file is no longer present")
            val bytes = cloud.download(cloudPath, before)
            check(CloudBytes.matches(bytes, before.sha1, before.size)) {
                "Downloaded file differs from its Steam manifest hash or size"
            }
            bytes
        }
    }

    @Throws(Exception::class)
    fun upload(cloudPath: String, bytes: ByteArray) {
        CloudPaths.requireValid(cloudPath)
        require(bytes.size.toLong() <= CloudPaths.MAX_FILE_SIZE) { "Farm file exceeds upload limit" }
        val immutable = bytes.copyOf()
        operation {
            cloud.upload(cloudPath, immutable)
            val after = cloud.list().singleOrNull { it.path == cloudPath }
            check(after != null && CloudBytes.matches(immutable, after.sha1, after.size)) {
                "Cloud upload could not be verified; remote must be checked before retry"
            }
        }
    }

    /** The returned adapter is permanently bound to the current SteamID. */
    fun asRemoteStore(): RemoteStore {
        val expected = getSteamId() ?: throw IllegalStateException("Steam is not authenticated")
        return object : RemoteStore {
            override fun list(): Map<String, RemoteFile> {
                requireAccount(expected)
                return listFarmFiles().associate { it.path to RemoteFile(it.path, it.sha1, it.size, it.timestamp) }
                    .also { requireAccount(expected) }
            }
            override fun download(path: String): ByteArray {
                requireAccount(expected)
                return this@NetworkFacade.download(path).also { requireAccount(expected) }
            }
            override fun upload(path: String, bytes: ByteArray) {
                requireAccount(expected)
                this@NetworkFacade.upload(path, bytes)
                requireAccount(expected)
            }
        }
    }

    private fun requireAccount(expected: String) {
        check(!closed && manager.isLoggedIn && auth.authState.value is AuthState.LoggedIn && authenticatedId == expected && pinnedId == expected && store.steamId.toString() == expected) {
            "Steam session identity changed or disconnected"
        }
    }

    private fun <T> operation(action: suspend () -> T): T {
        check(Looper.myLooper() != Looper.getMainLooper()) { "Blocking cloud operations require a worker thread" }
        val expected = synchronized(stateLock) {
            val id = getSteamId() ?: throw IllegalStateException("Steam is not authenticated")
            // onAuth can run just before the login coroutine finishes its harmless cleanup.
            check(!closed && auth.authState.value is AuthState.LoggedIn) { "Authentication is still in progress" }
            activeOperations++
            id
        }
        try {
            return networkLock.withLock {
                requireAccount(expected)
                runBlocking(Dispatchers.IO) { withTimeout(120_000L) { action() } }
                    .also { requireAccount(expected) }
            }
        } finally { synchronized(stateLock) { activeOperations-- } }
    }

    private fun notify(action: Listener.() -> Unit) {
        if (!closed) try { listener.action() } catch (_: Exception) { }
    }

    override fun close() = synchronized(stateLock) {
        check(activeOperations == 0) { "Cannot close during a cloud transfer" }
        if (!closed) {
            closed = true
            loginJob?.cancel()
            auth.destroy()
            scope.cancel()
            http.dispatcher.executorService.shutdown()
            http.connectionPool.evictAll()
        }
    }
}
