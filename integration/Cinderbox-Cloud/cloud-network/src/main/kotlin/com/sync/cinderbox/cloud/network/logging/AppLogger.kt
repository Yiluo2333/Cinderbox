package com.sync.cinderbox.cloud.network.logging

import android.util.Log

/** No files, tokens, credentials, URLs or exception messages are persisted. */
internal object AppLogger {
    fun d(tag: String, message: String) = Unit
    fun i(tag: String, message: String) = Unit
    fun w(tag: String, message: String) { Log.w(tag, "Steam network state changed") }
    fun e(tag: String, message: String, error: Throwable? = null) {
        Log.e(tag, "Steam network operation failed: ${error?.javaClass?.simpleName ?: "protocol"}")
    }
}
