package com.sync.cinderbox.cloud.network

import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.security.MessageDigest

/** Manifest identity describes canonical game-file bytes, including the game's own compression. */
internal object CloudBytes {
    fun sha1(bytes: ByteArray): String = MessageDigest.getInstance("SHA-1").digest(bytes)
        .let(::hex)

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 255) }

    fun matches(bytes: ByteArray, expectedSha1: String, expectedSize: Long): Boolean =
        bytes.size.toLong() == expectedSize && sha1(bytes) == expectedSha1

    fun readBounded(input: InputStream, reportedLength: Long, limit: Long = CloudPaths.MAX_FILE_SIZE): ByteArray {
        require(limit >= 0) { "Negative cloud size limit" }
        check(reportedLength <= limit) { "Cloud download exceeds size limit" }
        val output = ByteArrayOutputStream()
        val buffer = ByteArray(16 * 1024)
        var total = 0L
        while (true) {
            val read = input.read(buffer)
            if (read < 0) break
            if (read == 0) continue
            total += read
            check(total <= limit) { "Cloud download exceeds size limit" }
            output.write(buffer, 0, read)
        }
        return output.toByteArray()
    }
}
