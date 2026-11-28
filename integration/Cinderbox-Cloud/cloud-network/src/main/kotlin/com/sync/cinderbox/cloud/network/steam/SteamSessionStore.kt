package com.sync.cinderbox.cloud.network.steam

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import java.io.File
import java.security.KeyStore
import java.security.MessageDigest
import java.util.Properties
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** A new package-private encrypted slot; never opens the host or Companion login store. */
class SteamSessionStore(context: Context, isolatedStateRoot: File) {
    val storageRoot: File
    private val lock = Any()
    private val properties = Properties()
    private val key: SecretKey
    private val sessionFile: AtomicFile

    init {
        val root = isolatedStateRoot.canonicalFile
        val allowed = listOf(context.filesDir.canonicalFile, context.noBackupFilesDir.canonicalFile)
        require(allowed.any { root.path == it.path || root.path.startsWith(it.path + File.separator) }) {
            "Cloud state must be in this application's private files directory"
        }
        storageRoot = File(root, "steam-network-v1").canonicalFile
        check(storageRoot.isDirectory || storageRoot.mkdirs()) { "Cannot create isolated cloud session directory" }
        val alias = "${context.packageName}.cloud-network-session.v1"
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        key = (store.getKey(alias, null) as? SecretKey) ?: KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore"
        ).apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build())
        }.generateKey()
        sessionFile = AtomicFile(File(storageRoot, "session.enc"))
        if (sessionFile.baseFile.exists()) {
            val encrypted = sessionFile.openRead().use { input ->
                require(sessionFile.baseFile.length() <= 1024 * 1024) { "Cloud session exceeds storage limit" }
                input.readBytes()
            }
            decrypt(encrypted).inputStream().use { properties.load(it) }
        }
    }

    private fun get(name: String): String? = synchronized(lock) { properties.getProperty(name) }
    private fun put(name: String, value: String?) = synchronized(lock) {
        if (value == null) properties.remove(name) else properties.setProperty(name, value)
        val plaintext = java.io.ByteArrayOutputStream().use { output ->
            properties.store(output, "Cinderbox isolated cloud session"); output.toByteArray()
        }
        val encrypted = encrypt(plaintext)
        val output = sessionFile.startWrite()
        try { output.write(encrypted); sessionFile.finishWrite(output) }
        catch (error: Exception) { sessionFile.failWrite(output); throw error }
        plaintext.fill(0)
    }

    var username: String? get() = get("username"); set(value) = put("username", value)
    var accessToken: String? get() = get("access_token"); set(value) = put("access_token", value)
    var refreshToken: String? get() = get("refresh_token"); set(value) = put("refresh_token", value)
    var steamId: Long get() = get("steam_id")?.toLongOrNull() ?: 0L; set(value) = put("steam_id", value.toString())
    var cellId: Int get() = get("cell_id")?.toIntOrNull() ?: 0; set(value) = put("cell_id", value.toString())
    var machineName: String get() = get("machine_name") ?: "Cinderbox-Cloud-Android"; set(value) = put("machine_name", value)

    fun hasSession(): Boolean = !username.isNullOrBlank() && !refreshToken.isNullOrBlank()

    fun clear() = synchronized(lock) {
        properties.clear()
        sessionFile.delete()
        val sentry = File(storageRoot, "sentry")
        sentry.listFiles()?.filter { it.isFile }?.forEach { check(it.delete()) }
    }

    private fun encrypt(bytes: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        val iv = cipher.iv
        require(iv.size == 12) { "Unexpected GCM IV size" }
        return byteArrayOf(0x43, 0x53, 0x4e, 0x31) + iv + cipher.doFinal(bytes)
    }

    private fun decrypt(bytes: ByteArray): ByteArray {
        require(bytes.size >= 32 && bytes.copyOfRange(0, 4).contentEquals(byteArrayOf(0x43, 0x53, 0x4e, 0x31))) {
            "Invalid isolated cloud-session envelope"
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes.copyOfRange(4, 16)))
        return cipher.doFinal(bytes.copyOfRange(16, bytes.size))
    }
}
