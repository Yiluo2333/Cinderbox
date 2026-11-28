package com.sync.cinderbox.cloud.network

import android.content.Context
import android.os.Looper
import com.sync.cinderbox.cloud.core.RemoteFile
import com.sync.cinderbox.cloud.core.RemoteStore
import com.sync.cinderbox.cloud.network.steam.AuthState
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
    @Volatile private var closed = false
    @Volatile private var authenticatedId: String? = null
    @Volatile private var pinnedId: String? = store.steamId.takeIf { it > 0 }?.toString()
    private var loginJob: Job? = null
    private var activeOperations = 0

    init {
        scope.launch {
            auth.authState.collect { state ->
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
        startLogin(false) { auth.login(username.trim(), password) }
    }
    fun loginQr() = startLogin(false) { auth.loginWithQR() }
    fun restoreSession() {
        if (isAuthenticated()) { notify { onAuth(getSteamId()!!, store.username ?: "") }; return }
        if (!store.hasSession()) { notify { onState("IDLE", "No isolated cloud session is saved") }; return }
        startLogin(true) { auth.loginWithSavedSession() }
    }
    fun submitGuard(code: String): Boolean = auth.submit2FACode(code)
    /** useCode=true chooses code fallback; false waits for mobile approval. */
    fun approveDevice(useCode: Boolean): Boolean = auth.submitDeviceConfirmation(!useCode)

    fun cancelLogin() = synchronized(stateLock) {
        check(activeOperations == 0) { "Cannot cancel an active cloud transfer" }
        loginJob?.cancel()
        loginJob = null
        auth.cancelLogin()
        authenticatedId = null
    }

    fun logout() = synchronized(stateLock) {
        check(activeOperations == 0) { "Cannot change accounts during a cloud transfer" }
        loginJob?.cancel()
        loginJob = null
        authenticatedId = null
        pinnedId = null
        auth.logout()
    }

    private fun startLogin(resume: Boolean, action: suspend () -> Unit) {
        val job = synchronized(stateLock) {
            check(!closed) { "Cloud network is closed" }
            check(activeOperations == 0 && loginJob?.isActive != true) { "A cloud operation is already in progress" }
            check(!isAuthenticated()) { "Sign out before changing Steam accounts" }
            check(resume || !store.hasSession()) { "Restore or sign out of the saved cloud session before signing in again" }
            scope.launch(start = CoroutineStart.LAZY) {
                try { withTimeout(5 * 60_000L) { action() } }
                catch (error: CancellationException) { throw error }
                catch (error: Exception) { notify { onError("LOGIN_FAILED", "Steam login did not complete (${error.javaClass.simpleName})") } }
            }.also { loginJob = it }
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
