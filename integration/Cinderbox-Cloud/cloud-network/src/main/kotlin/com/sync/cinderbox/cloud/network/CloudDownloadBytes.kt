package com.sync.cinderbox.cloud.network

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.zip.CRC32
import java.util.zip.Inflater
import java.util.zip.ZipInputStream

/** Removes only verified HTTP/Steam envelopes, preserving the manifest's game-file bytes. */
internal object CloudDownloadBytes {
    data class Metadata(val fileSize: Int?, val permitsSteamEnvelope: Boolean)

    fun requireMetadata(path: String, expected: CloudFile, appId: Int?, fileSize: Int?, rawSize: Int?, sha: ByteArray?, encrypted: Boolean, deleted: Boolean): Metadata {
        // These protobuf fields are optional. A declared identity must agree; absence is not a declaration of zero.
        val hashMatch = sha == null || (sha.size == 20 && CloudBytes.hex(sha) == expected.sha1)
        val sizeMatch = rawSize == null || rawSize.toLong() == expected.size
        val appMatch = appId == null || appId == 413150
        check(path == expected.path && appMatch && !encrypted && !deleted && hashMatch && sizeMatch &&
            expected.size in 0..CloudPaths.MAX_FILE_SIZE && (fileSize == null || fileSize.toLong() in 0..CloudPaths.MAX_FILE_SIZE)) {
            "Steam download metadata rejected (expected=${expected.size} raw=${rawSize ?: -1} encoded=${fileSize ?: -1} shaPresent=${sha != null} shaMatch=$hashMatch sizeMatch=$sizeMatch encrypted=$encrypted deleted=$deleted appMatch=$appMatch)"
        }
        return Metadata(fileSize, fileSize != null && rawSize != null && sha != null)
    }

    fun decode(wire: ByteArray, expected: CloudFile, metadata: Metadata, contentEncodings: List<String>): ByteArray {
        val tokens = contentEncodings.flatMap { it.split(',') }.map { it.trim().lowercase(Locale.ROOT) }
        val encoding = when {
            tokens.isEmpty() || tokens == listOf("identity") -> "identity"
            tokens == listOf("gzip") -> "gzip"
            else -> "unsupported"
        }
        var candidate = wire
        fun reject(reason: String): Nothing = throw IllegalStateException(
            "Steam download rejected ($reason expected=${expected.size} actual=${candidate.size} wire=${wire.size} encoding=$encoding format=${format(wire)} candidateFormat=${format(candidate)} shaMatch=${CloudBytes.sha1(candidate) == expected.sha1} sizeMatch=${candidate.size.toLong() == expected.size})")
        if (encoding == "unsupported") reject("unsupported_encoding")
        // A gzip/ZIP belonging to the game is already canonical and must remain unchanged.
        if (CloudBytes.matches(candidate, expected.sha1, expected.size)) return candidate
        if (encoding == "gzip") {
            try {
                candidate = decodeSingleGzip(candidate, maxOf(expected.size, metadata.fileSize?.toLong() ?: expected.size))
            } catch (_: Exception) { reject("http_gzip_invalid_or_oversized") }
            if (CloudBytes.matches(candidate, expected.sha1, expected.size)) return candidate
        }
        // The SDK declares encoded and raw sizes separately. Magic alone never authorizes decoding.
        if (!metadata.permitsSteamEnvelope || candidate.size != metadata.fileSize) reject("manifest_mismatch")
        try {
            candidate = when (format(candidate)) {
                "gzip" -> decodeSingleGzip(candidate, expected.size)
                "zip" -> decodeSingleZip(candidate, expected.size)
                else -> reject("unsupported_envelope")
            }
        } catch (_: Exception) { reject("steam_envelope_invalid_or_oversized") }
        if (!CloudBytes.matches(candidate, expected.sha1, expected.size)) reject("manifest_mismatch")
        return candidate
    }

    private fun format(bytes: ByteArray): String = when {
        bytes.size >= 2 && bytes[0] == 0x1f.toByte() && bytes[1] == 0x8b.toByte() -> "gzip"
        bytes.size >= 4 && bytes[0] == 0x50.toByte() && bytes[1] == 0x4b.toByte() && bytes[2] == 3.toByte() && bytes[3] == 4.toByte() -> "zip"
        else -> "other"
    }

    /** Exactly one gzip member, including its CRC/size trailer; no ignored suffix or concatenation. */
    private fun decodeSingleGzip(bytes: ByteArray, limit: Long): ByteArray {
        fun u8(offset: Int): Int { check(offset in bytes.indices); return bytes[offset].toInt() and 255 }
        fun u16(offset: Int): Int = u8(offset) or (u8(offset + 1) shl 8)
        fun u32(offset: Int): Long = u16(offset).toLong() or (u16(offset + 2).toLong() shl 16)
        check(bytes.size >= 18 && u16(0) == 0x8b1f && u8(2) == 8)
        val flags = u8(3); check(flags and 0xe0 == 0)
        var start = 10
        if (flags and 4 != 0) { val length = u16(start); start += 2; check(length <= bytes.size - start); start += length }
        fun skipString() { while (u8(start++) != 0) { } }
        if (flags and 8 != 0) skipString()
        if (flags and 16 != 0) skipString()
        if (flags and 2 != 0) {
            val headerCrc = CRC32().also { it.update(bytes, 0, start) }.value and 0xffff
            check(headerCrc == u16(start).toLong()); start += 2
        }
        check(start <= bytes.size - 8)
        val output = ByteArrayOutputStream()
        val inflater = Inflater(true)
        val crc = CRC32()
        var total = 0L
        try {
            inflater.setInput(bytes, start, bytes.size - start)
            val buffer = ByteArray(16 * 1024)
            while (!inflater.finished()) {
                val count = inflater.inflate(buffer)
                if (count == 0) { check(inflater.finished()); break }
                total += count; check(total <= limit)
                output.write(buffer, 0, count); crc.update(buffer, 0, count)
            }
            val trailer = bytes.size - inflater.remaining
            check(trailer + 8 == bytes.size && u32(trailer) == crc.value && u32(trailer + 4) == total)
        } finally { inflater.end() }
        return output.toByteArray()
    }

    /** A bounded, single ordinary file; no extraction, entry selection or recursive decoding. */
    private fun decodeSingleZip(bytes: ByteArray, limit: Long): ByteArray {
        fun u16(offset: Int): Int {
            check(offset >= 0 && offset + 2 <= bytes.size)
            return (bytes[offset].toInt() and 255) or ((bytes[offset + 1].toInt() and 255) shl 8)
        }
        fun u32(offset: Int): Long = u16(offset).toLong() or (u16(offset + 2).toLong() shl 16)
        // Require a complete conventional ZIP directory and reject trailing/hidden payload.
        val end = (bytes.size - 22 downTo maxOf(0, bytes.size - 65557)).firstOrNull {
            u32(it) == 0x06054b50L && it + 22 + u16(it + 20) == bytes.size
        } ?: error("Missing ZIP directory")
        check(u16(end + 4) == 0 && u16(end + 6) == 0 && u16(end + 8) == 1 && u16(end + 10) == 1)
        val directorySize = u32(end + 12); val directoryOffset = u32(end + 16)
        check(directoryOffset + directorySize == end.toLong() && directorySize >= 46 && directoryOffset <= Int.MAX_VALUE)
        val directory = directoryOffset.toInt()
        check(u32(directory) == 0x02014b50L && u16(directory + 34) == 0 && u32(directory + 42) == 0L)
        val flags = u16(directory + 8); val method = u16(directory + 10)
        val crc = u32(directory + 16); val compressed = u32(directory + 20); val size = u32(directory + 24)
        val nameLength = u16(directory + 28); val extraLength = u16(directory + 30); val commentLength = u16(directory + 32)
        val attributes = u32(directory + 38); val fileType = (attributes ushr 16) and 0xf000
        check(flags and 1 == 0 && method in listOf(0, 8) && size == limit && size <= CloudPaths.MAX_FILE_SIZE)
        check(fileType == 0L || fileType == 0x8000L); check(attributes and 0x10 == 0L)
        check(46L + nameLength + extraLength + commentLength == directorySize)
        check(u32(0) == 0x04034b50L && u16(6) == flags && u16(8) == method && u16(26) == nameLength)
        val dataStart = 30L + u16(26) + u16(28); val dataEnd = dataStart + compressed
        check(dataStart <= bytes.size && dataEnd <= directoryOffset)
        check(bytes.copyOfRange(30, 30 + nameLength).contentEquals(bytes.copyOfRange(directory + 46, directory + 46 + nameLength)))
        if (flags and 8 == 0) {
            check(dataEnd == directoryOffset && u32(14) == crc && u32(18) == compressed && u32(22) == size)
        } else {
            val descriptorSize = directoryOffset - dataEnd; check(descriptorSize == 12L || descriptorSize == 16L)
            var descriptor = dataEnd.toInt()
            if (descriptorSize == 16L) { check(u32(descriptor) == 0x08074b50L); descriptor += 4 }
            check(u32(descriptor) == crc && u32(descriptor + 4) == compressed && u32(descriptor + 8) == size)
        }
        return ZipInputStream(ByteArrayInputStream(bytes)).use { zip ->
            val entry = checkNotNull(zip.nextEntry)
            val name = entry.name
            check(!entry.isDirectory && name.isNotEmpty() && name.length <= 2048 && !name.startsWith('/') &&
                name.none { it.isISOControl() || it == '\\' || it == ':' } && name.split('/').all { it.isNotEmpty() && it != "." && it != ".." })
            val result = CloudBytes.readBounded(zip, -1, limit)
            zip.closeEntry(); check(zip.nextEntry == null)
            check(result.size.toLong() == size && CRC32().also { it.update(result) }.value == crc)
            result
        }
    }
}
