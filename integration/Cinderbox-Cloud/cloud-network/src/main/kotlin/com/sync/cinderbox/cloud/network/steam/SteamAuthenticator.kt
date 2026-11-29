package com.sync.cinderbox.cloud.network.steam

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import com.sync.cinderbox.cloud.network.logging.AppLogger
import `in`.dragonbra.javasteam.enums.EResult
import `in`.dragonbra.javasteam.protobufs.steamclient.SteammessagesAuthSteamclient.EAuthSessionGuardType
import `in`.dragonbra.javasteam.steam.authentication.AuthPollResult
import `in`.dragonbra.javasteam.steam.authentication.AuthSession
import `in`.dragonbra.javasteam.steam.authentication.AuthSessionDetails
import `in`.dragonbra.javasteam.steam.authentication.AuthenticationException
import `in`.dragonbra.javasteam.steam.authentication.CredentialsAuthSession
import `in`.dragonbra.javasteam.steam.authentication.IChallengeUrlChanged
import `in`.dragonbra.javasteam.steam.authentication.QrAuthSession
import `in`.dragonbra.javasteam.steam.authentication.SteamAuthentication
import `in`.dragonbra.javasteam.steam.handlers.steamapps.callback.LicenseListCallback
import `in`.dragonbra.javasteam.steam.handlers.steamuser.LogOnDetails
import `in`.dragonbra.javasteam.steam.handlers.steamuser.callback.LoggedOffCallback
import `in`.dragonbra.javasteam.steam.handlers.steamuser.callback.LoggedOnCallback
import `in`.dragonbra.javasteam.steam.steamclient.callbacks.ConnectedCallback
import `in`.dragonbra.javasteam.steam.steamclient.callbacks.DisconnectedCallback
import java.util.concurrent.atomic.AtomicReference
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.CompletableFuture
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.future.await
import kotlinx.coroutines.future.asDeferred
import kotlinx.coroutines.launch
import kotlinx.coroutines.selects.select
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.supervisorScope

sealed class AuthState {
    data object Idle : AuthState()
    data object Connecting : AuthState()
    data class WaitingForDeviceConfirmation(val canUseCode: Boolean) : AuthState()
    data class WaitingFor2FA(val is2FACode: Boolean, val previousCodeWasIncorrect: Boolean = false) : AuthState()
    data class WaitingForQRScan(val challengeUrl: String) : AuthState()
    data object Authenticating : AuthState()
    data object LoggingIn : AuthState()
    data object LoggedIn : AuthState()
    data class Error(val message: String) : AuthState()
}

private fun AuthState.isTransientAttemptState(): Boolean = this is AuthState.Connecting ||
    this is AuthState.WaitingForDeviceConfirmation ||
    this is AuthState.WaitingFor2FA ||
    this is AuthState.WaitingForQRScan ||
    this is AuthState.Authenticating ||
    this is AuthState.LoggingIn

/** Chosen once for this attempt; never inferred from the order returned by Steam. */
enum class CredentialConfirmationMode { AUTO, APPROVE, GUARD }

private class ConfirmationModeUnavailableException(message: String) : Exception(message)
private class AuthTransportInterruptedException : Exception("Steam authentication transport interrupted")

/** Per-attempt, in-memory retry allowance; never extends the outer login deadline. */
internal class AuthReconnectBudget(private val now: () -> Long = System::nanoTime) {
    private var started: Long? = null
    private var attempts = 0
    fun nextDelayMillis(): Long? {
        val time = now()
        val first = started ?: time.also { started = it }
        if (attempts >= 24 || time - first >= 180_000_000_000L) return null
        val delay = (2_000L shl attempts.coerceAtMost(2)).coerceAtMost(8_000L)
        if (time - first + delay * 1_000_000L >= 180_000_000_000L) return null
        attempts++
        return delay
    }
    fun remainingMillis(): Long = started?.let {
        (180_000L - (now() - it) / 1_000_000L).coerceAtLeast(0L)
    } ?: 180_000L
}

class SteamAuthenticator(
    private val context: Context,
    private val clientManager: SteamClientManager,
    private val sessionStore: SteamSessionStore
) {
    companion object {
        private const val TAG = "SteamAuth"
        private const val CONNECT_TIMEOUT_MS = 30_000L
    }

    private val _authState = MutableStateFlow<AuthState>(AuthState.Idle)
    val authState: StateFlow<AuthState> = _authState.asStateFlow()

    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val authAttempts = AuthAttemptCoordinator()
    private val deviceConfirmationChoice = PendingDeviceConfirmationChoice()
    private val twoFactorChallenge = PendingTwoFactorChallenge()
    private val pendingLogOn = AtomicReference<PendingLogOn?>(null)
    private val pendingAuthCall = AtomicReference<PendingAuthCall?>(null)
    private val recovery = AtomicReference<LoginRecovery?>(null)
    private val transportEpoch = AtomicLong()
    private var autoReconnectJob: Job? = null

    @Volatile
    private var wasLoggedIn = false

    @Volatile
    private var isUserDisconnect = false

    init {
        registerCallbacks()
    }

    private fun registerCallbacks() {
        val cbMgr = clientManager.callbackMgr

        cbMgr.subscribe(ConnectedCallback::class.java) { onConnected() }
        cbMgr.subscribe(DisconnectedCallback::class.java) { onDisconnected(it) }
        cbMgr.subscribe(LoggedOnCallback::class.java) { onLoggedOn(it) }
        cbMgr.subscribe(LoggedOffCallback::class.java) { onLoggedOff(it) }
        cbMgr.subscribe(LicenseListCallback::class.java) { callback ->
            AppLogger.d(TAG, "Received ${callback.licenseList.size} licenses")
            clientManager.updateLicenses(callback.licenseList)
        }
    }

    private fun isNetworkAvailable(): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val network = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private suspend fun connectWithTimeout() {
        clientManager.connect()
        withTimeout(CONNECT_TIMEOUT_MS) {
            clientManager.connectionState.first { state ->
                state == ConnectionState.CONNECTED ||
                    state == ConnectionState.LOGGED_IN
            }
        }
        AppLogger.d(TAG, "Connected to CM server")
    }

    private fun isClockValid(): Boolean {
        val now = System.currentTimeMillis()
        val minValid = java.util.Calendar.getInstance().apply {
            set(2025, java.util.Calendar.JANUARY, 1, 0, 0, 0)
        }.timeInMillis
        return now > minValid
    }

    private suspend fun connectOrFail(attempt: AuthAttemptToken): Boolean {
        if (!isNetworkAvailable()) {
            AppLogger.w(TAG, "No network available")
            setState(attempt, AuthState.Error("No internet connection"))
            return false
        }
        if (!isClockValid()) {
            AppLogger.w(TAG, "Device clock appears incorrect")
            setState(attempt, AuthState.Error("Your device date and time are incorrect. Please enable automatic date/time in Settings."))
            return false
        }

        return try {
            connectWithTimeout()
            ensureActive(attempt)
            true
        } catch (_: TimeoutCancellationException) {
            AppLogger.e(TAG, "Connection timed out after retry")
            setState(attempt, AuthState.Error("Could not connect to Steam. Please try again."))
            clientManager.disconnect()
            false
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            AppLogger.e(TAG, "Connection failed", e)
            setState(attempt, AuthState.Error("Could not connect to Steam. Please try again."))
            clientManager.disconnect()
            false
        }
    }

    private suspend fun runAuthAttempt(kind: AuthAttemptKind, action: suspend (AuthAttemptToken) -> Unit) {
        val job = currentCoroutineContext()[Job]
            ?: throw IllegalStateException("Authentication requires a coroutine job")
        val attempt = authAttempts.tryBegin(kind, job)
        if (attempt == null) {
            AppLogger.w(TAG, "Ignored inactive or overlapping ${kind.name.lowercase()} authentication attempt")
            return
        }

        isUserDisconnect = false
        val loginRecovery = LoginRecovery(attempt.id)
        recovery.set(loginRecovery)
        var cancelled = false
        try {
            ensureActive(attempt)
            action(attempt)
        } catch (error: CancellationException) {
            cancelled = true
            throw error
        } finally {
            cancelPendingInput(attempt.id)
            clearPendingLogOn(attempt.id)
            pendingAuthCall.get()?.takeIf { it.attemptId == attempt.id }?.future?.cancel(true)
            recovery.compareAndSet(loginRecovery, null)
            authAttempts.finish(attempt) {
                if ((cancelled || job.isCancelled) && _authState.value !is AuthState.LoggedIn) {
                    // LoggedOn callbacks carry no attempt ID. A replacement attempt must
                    // cross a real transport shutdown before it can reuse this client.
                    clientManager.disconnect()
                }
                if ((cancelled || job.isCancelled) && _authState.value.isTransientAttemptState()) {
                    _authState.value = AuthState.Idle
                }
            }
        }
    }

    private fun setState(attempt: AuthAttemptToken, state: AuthState): Boolean = authAttempts.runIfActive(attempt.id) {
        _authState.value = state
    }

    private suspend fun ensureActive(attempt: AuthAttemptToken) {
        currentCoroutineContext().ensureActive()
        if (!authAttempts.isActive(attempt.id)) {
            throw CancellationException("Authentication attempt is no longer active")
        }
    }

    private fun markResumable(attempt: AuthAttemptToken) {
        authAttempts.runIfActive(attempt.id) {
            recovery.get()?.takeIf { it.attemptId == attempt.id }?.resumable = true
        }
    }

    private fun needsReconnect(attempt: AuthAttemptToken): Boolean {
        val state = clientManager.connectionState.value
        return recovery.get()?.takeIf { it.attemptId == attempt.id }?.interrupted == true ||
            (state != ConnectionState.CONNECTED && state != ConnectionState.LOGGED_IN)
    }

    /** JavaSteam cancels its RPC future before the queued disconnect callback may be delivered. */
    private suspend fun confirmedTransportLoss(attempt: AuthAttemptToken): Boolean {
        ensureActive(attempt)
        if (needsReconnect(attempt)) return true
        return withTimeoutOrNull(1_500L) {
            while (!needsReconnect(attempt)) { ensureActive(attempt); delay(25L) }
            true
        } == true
    }

    private suspend fun reconnect(attempt: AuthAttemptToken) {
        val state = recovery.get()?.takeIf { it.attemptId == attempt.id && it.resumable }
            ?: throw AuthTransportInterruptedException()
        val previous = state.resumeState ?: _authState.value.also { state.resumeState = it }
        while (needsReconnect(attempt)) {
            ensureActive(attempt)
            val pause = state.budget.nextDelayMillis() ?: throw AuthTransportInterruptedException()
            setState(attempt, AuthState.Connecting)
            delay(pause)
            try {
                withTimeout(state.budget.remainingMillis().coerceAtLeast(1L)) { connectWithTimeout() }
                ensureActive(attempt)
                authAttempts.runIfActive(attempt.id) {
                    if (clientManager.connectionState.value == ConnectionState.CONNECTED ||
                        clientManager.connectionState.value == ConnectionState.LOGGED_IN) {
                        state.interrupted = false
                        state.resumeState = null
                        _authState.value = previous
                    }
                }
            } catch (_: TimeoutCancellationException) {
                ensureActive(attempt)
                clientManager.disconnect()
                if (state.budget.remainingMillis() == 0L) throw AuthTransportInterruptedException()
            } catch (_: java.io.IOException) {
                ensureActive(attempt)
                clientManager.disconnect()
            }
        }
    }

    private suspend fun <T> awaitAuthCall(
        attempt: AuthAttemptToken,
        retry: Boolean = true,
        create: (CoroutineScope) -> CompletableFuture<T>
    ): T {
        while (true) {
            ensureActive(attempt)
            if (needsReconnect(attempt)) reconnect(attempt)
            try {
                // A cancelled future can finish before its coroutine child finishes cleanup.
                // Supervisor scope both isolates the SDK failure and joins that child before retry.
                return supervisorScope {
                    val future = create(CoroutineScope(currentCoroutineContext()))
                    val pending = PendingAuthCall(attempt.id, future)
                    check(pendingAuthCall.compareAndSet(null, pending)) { "Overlapping Steam authentication RPC" }
                    try {
                        if (needsReconnect(attempt)) future.cancel(true)
                        future.await().also { ensureActive(attempt) }
                    } finally {
                        pendingAuthCall.compareAndSet(pending, null)
                        future.cancel(true)
                    }
                }
            } catch (error: CancellationException) {
                // A parent/user cancellation must never become a network retry.
                ensureActive(attempt)
                if (!confirmedTransportLoss(attempt)) throw error
                if (!retry) throw AuthTransportInterruptedException()
                reconnect(attempt)
            }
        }
    }

    suspend fun login(
        username: String,
        password: String,
        confirmationMode: CredentialConfirmationMode = CredentialConfirmationMode.AUTO
    ) {
        runAuthAttempt(AuthAttemptKind.CREDENTIALS) { attempt ->
            AppLogger.i(TAG, "Login attempt for user: ${username.take(2)}***")
            setState(attempt, AuthState.Connecting)
            if (connectOrFail(attempt)) {
                authenticateWithCredentials(attempt, username, password, confirmationMode)
            }
        }
    }

    suspend fun loginWithQR() {
        runAuthAttempt(AuthAttemptKind.QR) { attempt ->
            AppLogger.i(TAG, "QR login attempt")
            setState(attempt, AuthState.Connecting)
            if (connectOrFail(attempt)) {
                startQRAuthentication(attempt)
            }
        }
    }

    fun cancelQRLogin() {
        val cancelled = authAttempts.cancelActive(AuthAttemptKind.QR) {
            _authState.value is AuthState.WaitingForQRScan
        } ?: return
        cancelPendingInput(cancelled.id)
        clearPendingLogOn(cancelled.id)
        _authState.value = AuthState.Idle
    }

    suspend fun loginWithSavedSession() {
        if (clientManager.isLoggedIn) {
            AppLogger.d(TAG, "Saved session resume skipped because Steam is already logged in")
            return
        }

        runAuthAttempt(AuthAttemptKind.RESUME_SESSION) { attempt ->
            val username = sessionStore.username
            val refreshToken = sessionStore.refreshToken
            if (username == null || refreshToken == null) {
                AppLogger.i(TAG, "No saved session to resume")
                setState(attempt, AuthState.Idle)
                return@runAuthAttempt
            }

            AppLogger.i(TAG, "Attempting saved session resume for ${username.take(2)}***")
            setState(attempt, AuthState.Connecting)
            if (connectOrFail(attempt)) {
                try {
                    markResumable(attempt)
                    logOnWithToken(attempt, username, refreshToken)
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    AppLogger.e(TAG, "Saved session resume failed", e)
                    setState(attempt, AuthState.Error("Could not connect to Steam. Please try again."))
                }
            }
        }
    }

    private fun onConnected() {
        clientManager.onConnected()
        AppLogger.d(TAG, "Connected callback received")
    }

    private suspend fun authenticateWithCredentials(
        attempt: AuthAttemptToken,
        username: String,
        password: String,
        confirmationMode: CredentialConfirmationMode
    ) {
        AppLogger.d(TAG, "Authenticating with credentials for ${username.take(2)}***")
        setState(attempt, AuthState.Authenticating)

        try {
            val authDetails = AuthSessionDetails().apply {
                this.username = username
                this.password = password
                this.deviceFriendlyName = "Cinderbox Cloud for Android"
                this.persistentSession = true
            }
            val attemptScope = CoroutineScope(currentCoroutineContext() + Dispatchers.IO)

            val session = SteamAuthentication(clientManager.client)
                .beginAuthSessionViaCredentials(authDetails, attemptScope)
                .await()
            ensureActive(attempt)
            markResumable(attempt)

            val pollResponse = completeCredentialsAuthentication(attempt, session, attemptScope, confirmationMode)
            ensureActive(attempt)

            logOnWithToken(attempt, username, pollResponse.refreshToken, pollResponse)
        } catch (e: CancellationException) {
            throw e
        } catch (e: ConfirmationModeUnavailableException) {
            setState(attempt, AuthState.Error(e.message ?: "Steam 不支持所选验证方式，请返回选择其他登录方式"))
        } catch (e: AuthenticationException) {
            AppLogger.e(TAG, "Credential authentication failed", e)
            val message = when (e.result) {
                EResult.InvalidPassword -> "Invalid password or expired token"
                EResult.Expired -> "Session expired, please log in again"
                else -> "Steam authentication failed. Check your credentials and try again."
            }
            setState(attempt, AuthState.Error(message))
        } catch (e: Exception) {
            AppLogger.e(TAG, "Credential authentication connection failure", e)
            setState(attempt, AuthState.Error("Could not connect to Steam. Please try again."))
        }
    }

    private suspend fun completeCredentialsAuthentication(
        attempt: AuthAttemptToken,
        session: CredentialsAuthSession,
        attemptScope: CoroutineScope,
        confirmationMode: CredentialConfirmationMode
    ): AuthPollResult {
        val confirmations = session.allowedConfirmations
        val noGuard = confirmations.firstOrNull {
            it.confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_None
        }
        var confirmation = when (confirmationMode) {
            CredentialConfirmationMode.AUTO -> confirmations.firstOrNull()
                ?: throw AuthenticationException("There are no allowed confirmations")
            CredentialConfirmationMode.APPROVE -> noGuard ?: confirmations.firstOrNull {
                it.confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceConfirmation
            } ?: throw ConfirmationModeUnavailableException(
                "此账号当前不支持 Approve 手机确认，请返回选择“账号密码 + Guard”"
            )
            CredentialConfirmationMode.GUARD -> noGuard ?: confirmations.firstOrNull {
                it.confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceCode
            } ?: confirmations.firstOrNull {
                it.confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_EmailCode
            } ?: throw ConfirmationModeUnavailableException(
                "此账号当前不支持 Guard 验证码，请返回选择“账号密码 + Approve”或“二维码”"
            )
        }

        if (confirmation.confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceConfirmation) {
            val fallback = if (confirmationMode == CredentialConfirmationMode.AUTO) {
                session.allowedConfirmations.firstOrNull { it.confirmationType.isCodeConfirmation() }
            } else null
            val choice = deviceConfirmationChoice.awaitChoice(attempt.id)
            AppLogger.i(TAG, "Steam Guard requires device confirmation")
            setState(attempt, AuthState.WaitingForDeviceConfirmation(canUseCode = fallback != null))

            // Steam approval arrives remotely; opening or confirming in our UI is not required.
            // Keep the code choice live while polling, and stop the poll before switching modes.
            val mobileResult = coroutineScope {
                val polling = async {
                    pollUntilResult(attempt, session, delayBeforeFirstPoll = true)
                }
                try {
                    select<AuthPollResult?> {
                        polling.onAwait { it }
                        choice.asDeferred().onAwait { useMobileApproval ->
                            if (useMobileApproval) polling.await() else null
                        }
                    }
                } finally {
                    polling.cancelAndJoin()
                }
            }
            ensureActive(attempt)
            if (mobileResult != null) {
                setState(attempt, AuthState.Authenticating)
                return mobileResult
            }

            confirmation = fallback
                ?: throw AuthenticationException("No Steam Guard code fallback is available")
        }

        return when (val confirmationType = confirmation.confirmationType) {
            EAuthSessionGuardType.k_EAuthSessionGuardType_None -> {
                pollUntilResult(attempt, session, delayBeforeFirstPoll = false)
            }

            EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceCode,
            EAuthSessionGuardType.k_EAuthSessionGuardType_EmailCode -> {
                submitSteamGuardCode(attempt, session, confirmationType, attemptScope)
                pollUntilResult(attempt, session, delayBeforeFirstPoll = false)
            }

            EAuthSessionGuardType.k_EAuthSessionGuardType_Unknown -> {
                throw AuthenticationException("There are no allowed confirmations")
            }

            else -> throw AuthenticationException("Unsupported confirmation type $confirmationType")
        }
    }

    private suspend fun submitSteamGuardCode(
        attempt: AuthAttemptToken,
        session: CredentialsAuthSession,
        confirmationType: EAuthSessionGuardType,
        attemptScope: CoroutineScope
    ) {
        val isDeviceCode = confirmationType == EAuthSessionGuardType.k_EAuthSessionGuardType_DeviceCode
        val invalidCodeResult = if (isDeviceCode) {
            EResult.TwoFactorCodeMismatch
        } else {
            EResult.InvalidLoginAuthCode
        }
        var previousCodeWasIncorrect = false

        while (true) {
            val challenge = twoFactorChallenge.awaitCode(attempt.id)
            AppLogger.i(
                TAG,
                "Steam Guard requires ${if (isDeviceCode) "device" else "email"} code " +
                    "(incorrect=$previousCodeWasIncorrect)"
            )
            setState(
                attempt,
                AuthState.WaitingFor2FA(
                    is2FACode = isDeviceCode,
                    previousCodeWasIncorrect = previousCodeWasIncorrect
                )
            )

            val code = challenge.await()
            ensureActive(attempt)
            setState(attempt, AuthState.Authenticating)

            try {
                // A Guard code is never replayed after an ambiguous network failure.
                // Preserve the challenge, reconnect, and ask the user for a fresh code.
                awaitAuthCall(attempt, retry = false) { scope ->
                    session.sendSteamGuardCode(code, confirmationType, scope)
                }
                return
            } catch (_: AuthTransportInterruptedException) {
                reconnect(attempt)
                previousCodeWasIncorrect = false
            } catch (e: AuthenticationException) {
                if (e.result != invalidCodeResult) {
                    throw e
                }
                previousCodeWasIncorrect = true
            }
        }
    }

    private suspend fun pollUntilResult(
        attempt: AuthAttemptToken,
        session: AuthSession,
        delayBeforeFirstPoll: Boolean
    ): AuthPollResult {
        var shouldDelay = delayBeforeFirstPoll
        while (true) {
            ensureActive(attempt)
            if (shouldDelay) {
                delay(pollingIntervalMillis(session.pollingInterval))
            }
            shouldDelay = true

            // JavaSteam creates a coroutine-backed future in this scope. Bind it to
            // this polling job so cancelAndJoin also waits for its local cleanup.
            val result = awaitAuthCall(attempt) { pollScope -> session.pollAuthSessionStatus(pollScope) }
            ensureActive(attempt)
            if (result != null) {
                return result
            }
        }
    }

    fun submit2FACode(code: String): Boolean {
        val attempt = authAttempts.activeAttempt()
        if (attempt == null || _authState.value !is AuthState.WaitingFor2FA) {
            AppLogger.w(TAG, "Ignored unexpected 2FA code submission")
            return false
        }

        val submitted = twoFactorChallenge.submit(attempt.id, code) {
            setState(attempt, AuthState.Authenticating)
        }
        if (!submitted) {
            AppLogger.w(TAG, "Ignored empty or duplicate 2FA code submission")
        }
        return submitted
    }

    fun submitDeviceConfirmation(useMobileApproval: Boolean): Boolean {
        val attempt = authAttempts.activeAttempt()
        val state = _authState.value as? AuthState.WaitingForDeviceConfirmation
        if (attempt == null || state == null || (!useMobileApproval && !state.canUseCode)) {
            AppLogger.w(TAG, "Ignored unexpected device confirmation choice")
            return false
        }
        // A repeated UI hint must neither gate remote approval nor consume code fallback.
        if (useMobileApproval) return true

        val submitted = deviceConfirmationChoice.submit(attempt.id, useMobileApproval) {
            setState(attempt, AuthState.Authenticating)
        }
        if (!submitted) {
            AppLogger.w(TAG, "Ignored duplicate device confirmation choice")
        }
        return submitted
    }

    private suspend fun startQRAuthentication(attempt: AuthAttemptToken) {
        AppLogger.i(TAG, "Starting QR authentication")
        var qrSession: QrAuthSession? = null
        try {
            val authDetails = AuthSessionDetails().apply {
                deviceFriendlyName = "Cinderbox Cloud for Android"
                persistentSession = true
            }
            val attemptScope = CoroutineScope(currentCoroutineContext() + Dispatchers.IO)

            qrSession = SteamAuthentication(clientManager.client)
                .beginAuthSessionViaQR(authDetails, attemptScope)
                .await()
            ensureActive(attempt)
            markResumable(attempt)

            qrSession.challengeUrlChanged = IChallengeUrlChanged { session ->
                if (session != null && authAttempts.isActive(attempt.id)) {
                    setState(attempt, AuthState.WaitingForQRScan(session.challengeUrl))
                }
            }
            setState(attempt, AuthState.WaitingForQRScan(qrSession.challengeUrl))

            val pollResult = pollUntilResult(
                attempt = attempt,
                session = qrSession,
                delayBeforeFirstPoll = false
            )
            ensureActive(attempt)

            logOnWithToken(attempt, pollResult.accountName, pollResult.refreshToken, pollResult)
        } catch (e: CancellationException) {
            throw e
        } catch (e: AuthenticationException) {
            AppLogger.e(TAG, "QR authentication expired or was rejected", e)
            setState(attempt, AuthState.Error("QR login expired. Try again."))
        } catch (e: Exception) {
            AppLogger.e(TAG, "QR authentication failed", e)
            setState(attempt, AuthState.Error("QR login failed. Please try again."))
        } finally {
            qrSession?.challengeUrlChanged = null
        }
    }

    private suspend fun logOnWithToken(
        attempt: AuthAttemptToken,
        username: String,
        refreshToken: String,
        newAuthResult: AuthPollResult? = null
    ) {
        val details = LogOnDetails().apply {
            this.username = username
            this.accessToken = refreshToken
            this.shouldRememberPassword = true
        }

        while (true) {
            ensureActive(attempt)
            if (needsReconnect(attempt)) reconnect(attempt)
            val callbackResult = CompletableDeferred<LoggedOnCallback>()
            val pending = PendingLogOn(attempt.id, transportEpoch.get(), callbackResult)
            try {
                val initiated = authAttempts.runIfActiveOn(attempt.id, Dispatchers.IO) {
                    check(pendingLogOn.compareAndSet(null, pending)) {
                        "Another Steam logon callback is already pending"
                    }
                    if (needsReconnect(attempt) || pending.epoch != transportEpoch.get()) {
                        callbackResult.completeExceptionally(AuthTransportInterruptedException())
                    } else {
                        AppLogger.d(TAG, "Auth state -> LoggingIn (user=${username.take(2)}***)")
                        _authState.value = AuthState.LoggingIn
                        clientManager.user.logOn(details)
                    }
                }
                if (!initiated) throw CancellationException("Authentication ended before Steam logon started")

                val callback = withTimeout(60_000L) { callbackResult.await() }
                ensureActive(attempt)
                if (handleLoggedOn(attempt, username, newAuthResult, callback, pending.epoch)) return
                throw AuthTransportInterruptedException()
            } catch (_: AuthTransportInterruptedException) {
                ensureActive(attempt)
                // Release the old callback slot before reconnecting. Late old-CM callbacks
                // are ignored until the new connected callback has crossed the FIFO queue.
            } finally {
                pendingLogOn.compareAndSet(pending, null)
                callbackResult.cancel()
            }
            reconnect(attempt)
        }
    }

    private fun onLoggedOn(callback: LoggedOnCallback) {
        val pending = pendingLogOn.get()
        if (pending == null || !authAttempts.isActive(pending.attemptId) ||
            pending.epoch != transportEpoch.get() || needsReconnectForCallback(pending.attemptId)) {
            AppLogger.w(TAG, "Ignoring logon callback without an active authentication attempt")
            return
        }
        pending.result.complete(callback)
    }

    private fun handleLoggedOn(
        attempt: AuthAttemptToken,
        username: String,
        newAuthResult: AuthPollResult?,
        callback: LoggedOnCallback,
        expectedEpoch: Long
    ): Boolean {
        var handled = false
        authAttempts.runIfActive(attempt.id) {
            if (expectedEpoch != transportEpoch.get() || needsReconnect(attempt)) return@runIfActive
            handled = true
            if (callback.result == EResult.OK) {
                AppLogger.i(TAG, "Logon OK (cellId=${callback.cellID})")
                if (newAuthResult != null) {
                    sessionStore.username = username
                    sessionStore.accessToken = newAuthResult.accessToken
                    sessionStore.refreshToken = newAuthResult.refreshToken
                }
                callback.clientSteamID?.let { steamId ->
                    sessionStore.steamId = steamId.convertToUInt64()
                }
                sessionStore.cellId = callback.cellID

                wasLoggedIn = true
                clientManager.onLoggedIn()
                _authState.value = AuthState.LoggedIn
            } else {
                val msg = when (callback.result) {
                    EResult.AccountLogonDenied -> "Steam Guard email code required"
                    EResult.AccountLoginDeniedNeedTwoFactor -> "Steam Guard mobile code required"
                    EResult.InvalidPassword -> "Invalid password or expired token"
                    EResult.TwoFactorCodeMismatch -> "Invalid 2FA code"
                    EResult.Expired -> "Session expired, please log in again"
                    else -> "Steam authentication failed. Check your credentials and try again."
                }
                AppLogger.w(TAG, "Logon failed (${callback.result}): $msg")
                _authState.value = AuthState.Error(msg)

                if (callback.result == EResult.InvalidPassword || callback.result == EResult.Expired) {
                    sessionStore.accessToken = null
                    sessionStore.refreshToken = null
                }
            }
        }
        return handled
    }

    private fun needsReconnectForCallback(attemptId: Long): Boolean =
        recovery.get()?.takeIf { it.attemptId == attemptId }?.interrupted == true ||
            clientManager.connectionState.value != ConnectionState.CONNECTED

    private fun onLoggedOff(callback: LoggedOffCallback) {
        AppLogger.d(TAG, "Logged off: ${callback.result}")
        val connectionState = clientManager.connectionState.value
        if (connectionState != ConnectionState.CONNECTED && connectionState != ConnectionState.LOGGED_IN) {
            // A replacement attempt can already be waiting for the old CM to
            // close. Its queued callbacks do not belong to the new connection.
            AppLogger.d(TAG, "Ignoring logoff from an unavailable Steam transport")
            return
        }
        wasLoggedIn = false
        clientManager.onLoggedOff()
        if (handleActiveConnectionLoss(_authState.value)) {
            return
        }
        _authState.value = AuthState.Idle
    }

    private fun onDisconnected(callback: DisconnectedCallback) {
        val appDisconnect = isUserDisconnect
        val userInitiated = appDisconnect || callback.isUserInitiated
        val currentAuthState = _authState.value
        val disposition = clientManager.onDisconnected(userInitiated = userInitiated)
        if (disposition == DisconnectDisposition.RETRY_PENDING) {
            val attempt = authAttempts.activeAttempt()
            var fallbackStarted = false
            if (attempt != null && currentAuthState is AuthState.Connecting) {
                authAttempts.runIfActive(attempt.id) {
                    if (_authState.value is AuthState.Connecting) {
                        fallbackStarted = clientManager.retryPendingConnection()
                    }
                }
            }
            if (fallbackStarted) {
                AppLogger.d(TAG, "Initial CM connection failed; continuing with the fallback transport")
                return
            }
            clientManager.abandonPendingRetry()
        }
        if (shouldIgnoreTransportDisconnect(callback.isUserInitiated, appDisconnect)) {
            AppLogger.d(TAG, "Ignoring intentional disconnect used to replace the Steam transport")
            preserveActiveChallengeOnDisconnect()
            return
        }

        AppLogger.d(
            TAG,
            "Disconnected (userInitiated=$userInitiated, wasLoggedIn=$wasLoggedIn, authState=${currentAuthState::class.simpleName})"
        )
        if (!userInitiated && preserveActiveChallengeOnDisconnect()) return
        if (handleActiveConnectionLoss(_authState.value)) {
            return
        }

        if (!userInitiated && wasLoggedIn && sessionStore.hasSession()) {
            AppLogger.d(TAG, "Auto-reconnecting in 2s...")
            _authState.value = AuthState.Connecting
            autoReconnectJob?.cancel()
            autoReconnectJob = scope.launch {
                delay(2000)
                if (clientManager.isLoggedIn) {
                    return@launch
                }
                loginWithSavedSession()
                if (_authState.value is AuthState.Error) {
                    wasLoggedIn = false
                }
            }
        } else if (!userInitiated && currentAuthState is AuthState.LoggedIn) {
            _authState.value = AuthState.Idle
        }
    }

    /** Only the established auth session can survive transport loss; never recreate credentials. */
    private fun preserveActiveChallengeOnDisconnect(): Boolean {
        val attempt = authAttempts.activeAttempt() ?: return false
        var preserved = false
        authAttempts.runIfActive(attempt.id) {
            val state = recovery.get()?.takeIf { it.attemptId == attempt.id && it.resumable }
                ?: return@runIfActive
            if (_authState.value is AuthState.LoggedIn || _authState.value is AuthState.Error) return@runIfActive
            state.interrupted = true
            transportEpoch.incrementAndGet()
            pendingAuthCall.get()?.takeIf { it.attemptId == attempt.id }?.future?.cancel(true)
            pendingLogOn.get()?.takeIf { it.attemptId == attempt.id }?.result
                ?.completeExceptionally(AuthTransportInterruptedException())
            preserved = true
        }
        return preserved
    }

    private fun handleActiveConnectionLoss(currentAuthState: AuthState): Boolean {
        if (authAttempts.activeAttempt() == null) {
            return false
        }
        if (currentAuthState is AuthState.Error) {
            return true
        }
        if (currentAuthState is AuthState.LoggedIn) {
            return false
        }

        val cancelled = authAttempts.cancelActive() ?: return true
        cancelPendingInput(cancelled.id)
        clearPendingLogOn(cancelled.id)
        val message = if (currentAuthState is AuthState.Connecting) {
            "Could not connect to Steam. Please try again."
        } else {
            "Steam disconnected during login. Please try again."
        }
        _authState.value = AuthState.Error(message)
        return true
    }

    /** Preserve a login whose success was committed before foreground protection ended. */
    fun cancelPendingLogin(cancelWaiting: () -> Unit): Boolean {
        val result = authAttempts.cancelPending({ _authState.value !is AuthState.LoggedIn }, cancelWaiting) ?: return false
        isUserDisconnect = true
        wasLoggedIn = false
        autoReconnectJob?.cancel()
        autoReconnectJob = null
        result.attempt?.let { cancelled ->
            cancelPendingInput(cancelled.id)
            clearPendingLogOn(cancelled.id)
        }
        _authState.value = AuthState.Idle
        clientManager.disconnect()
        return true
    }

    fun cancelLogin() {
        isUserDisconnect = true
        wasLoggedIn = false
        autoReconnectJob?.cancel()
        autoReconnectJob = null
        authAttempts.cancelActive()?.let { cancelled ->
            cancelPendingInput(cancelled.id)
            clearPendingLogOn(cancelled.id)
        }
        _authState.value = AuthState.Idle
        clientManager.disconnect()
    }

    fun logout() {
        isUserDisconnect = true
        wasLoggedIn = false
        autoReconnectJob?.cancel()
        autoReconnectJob = null
        authAttempts.cancelActive()?.let { cancelled ->
            cancelPendingInput(cancelled.id)
            clearPendingLogOn(cancelled.id)
        }
        sessionStore.clear()
        _authState.value = AuthState.Idle
        clientManager.disconnect()
    }

    fun destroy() {
        authAttempts.cancelActive()?.let { cancelled ->
            cancelPendingInput(cancelled.id)
            clearPendingLogOn(cancelled.id)
        }
        scope.cancel()
        clientManager.destroy()
    }

    private fun cancelPendingInput(attemptId: Long) {
        twoFactorChallenge.cancel(attemptId)
        deviceConfirmationChoice.cancel(attemptId)
    }

    private fun clearPendingLogOn(attemptId: Long) {
        while (true) {
            val pending = pendingLogOn.get() ?: return
            if (pending.attemptId != attemptId) {
                return
            }
            if (pendingLogOn.compareAndSet(pending, null)) {
                pending.result.cancel(CancellationException("Authentication attempt ended"))
                return
            }
        }
    }

    private data class PendingLogOn(val attemptId: Long, val epoch: Long, val result: CompletableDeferred<LoggedOnCallback>)
    private data class PendingAuthCall(val attemptId: Long, val future: CompletableFuture<*>)
    private class LoginRecovery(val attemptId: Long) {
        @Volatile var resumable = false
        @Volatile var interrupted = false
        var resumeState: AuthState? = null
        val budget = AuthReconnectBudget()
    }
}
