package com.sync.cinderbox.cloud.network

import com.google.protobuf.AbstractMessage
import com.google.protobuf.ByteString
import com.google.protobuf.GeneratedMessage
import com.sync.cinderbox.cloud.network.steam.CloudRpcMethod
import com.sync.cinderbox.cloud.network.steam.SteamCloudRpc
import com.sync.cinderbox.cloud.network.steam.SteamCloudService
import `in`.dragonbra.javasteam.base.ClientMsgProtobuf
import `in`.dragonbra.javasteam.base.PacketClientMsgProtobuf
import `in`.dragonbra.javasteam.enums.EMsg
import `in`.dragonbra.javasteam.enums.EResult
import `in`.dragonbra.javasteam.protobufs.steamclient.SteammessagesCloudSteamclient.*
import `in`.dragonbra.javasteam.steam.handlers.steamunifiedmessages.callback.ServiceMethodResponse
import java.io.ByteArrayOutputStream
import java.util.zip.CRC32
import java.util.zip.GZIPOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlinx.coroutines.runBlocking
import okhttp3.Call
import okhttp3.Callback
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Timeout

/** Real serialized RPC replies plus synthetic HTTP bodies; no sockets, credentials or user saves. */
internal object SteamCloudDownloadTest {
    private const val PATH = "%WinAppDataRoaming%StardewValley/Saves/Farm_12345/Farm_12345"
    private const val SECRET_QUERY = "synthetic-private-query"
    private const val SECRET_HEADER = "synthetic-private-header"
    private const val SECRET_BODY = "SYNTHETIC_SAVE_CONTENT"
    private var assertions = 0
    private fun expect(value: Boolean, message: String) { assertions++; check(value) { message } }
    private fun metadata(bytes: ByteArray) = CloudFile(PATH, CloudBytes.sha1(bytes), bytes.size.toLong(), 1700000000000, "Farm_12345", "Farm_12345")

    private data class Fixture(
        val raw: ByteArray, val wire: ByteArray = raw, val expected: CloudFile = metadata(raw),
        val rawSize: Int = raw.size, val transmittedSize: Int = wire.size,
        val sha: ByteArray = java.security.MessageDigest.getInstance("SHA-1").digest(raw),
        val encoding: String? = null, val encrypted: Boolean = false, val deleted: Boolean = false,
        val appId: Int = SteamCloudService.APP_ID, val suppliedAcceptEncoding: String? = null,
        val appIdPresent: Boolean = true, val fileSizePresent: Boolean = true, val rawSizePresent: Boolean = true,
        val shaPresent: Boolean = true, val encryptedPresent: Boolean = true, val deletedPresent: Boolean = true,
        val extraEncodings: List<String> = emptyList()
    )

    @JvmStatic fun main(args: Array<String>) { runBlocking { run() } }

    suspend fun run(): Int {
        assertions = 0
        val raw = ("<SaveGame><farmName>" + SECRET_BODY + "</farmName></SaveGame>").toByteArray()
        val nativeGzip = gzip(raw)
        val nativeZip = zip(listOf("native-save" to raw))
        var cases = 0
        val failed = mutableListOf<String>()
        suspend fun case(name: String, fixture: Fixture, accept: Boolean, noHttp: Boolean = false) {
            cases++
            try {
                val transport = ReplyTransport(fixture)
                val http = SyntheticHttp(fixture)
                val service = SteamCloudService(transport, http)
                var result: ByteArray? = null
                val failure = try { result = download(service, fixture.expected); null } catch (error: Exception) { error }
                if (accept) {
                    expect(failure == null, "Successful synthetic download was rejected (" + failure?.javaClass?.simpleName + ")")
                    expect(result!!.contentEquals(fixture.raw), "Downloaded bytes differ from manifest raw bytes")
                    expect(CloudBytes.matches(result!!, fixture.expected.sha1, fixture.expected.size), "Accepted bytes fail exact manifest identity")
                    expect(http.calls == 1, "Successful download did not perform exactly one HTTP request")
                    expect(http.closed, "Successful download leaked its response body")
                } else {
                    expect(failure != null, "Invalid synthetic download was accepted")
                    val messages = generateSequence(failure as Throwable?) { it.cause }.mapNotNull { it.message }.joinToString(" | ")
                    for (secret in listOf(SECRET_QUERY, SECRET_HEADER, SECRET_BODY)) {
                        expect(secret !in messages, "Failure diagnostic exposed synthetic sensitive data")
                    }
                    if (noHttp) expect(http.calls == 0, "Rejected metadata reached HTTP")
                    else if (http.calls > 0) expect(http.closed, "Rejected download leaked its response body")
                }
                if (transport.calls > 0) expect(transport.lastPath == PATH, "RPC download path changed")
                println("CLOUD_DOWNLOAD_CASE name=$name passed=true")
            } catch (error: Throwable) {
                failed += name
                println("CLOUD_DOWNLOAD_CASE name=$name passed=false kind=" + error.javaClass.simpleName)
            }
        }
        case("plain_exact", Fixture(raw), true)
        case("native_gzip_unchanged", Fixture(nativeGzip), true)
        case("native_zip_unchanged", Fixture(nativeZip), true)
        case("http_gzip", Fixture(raw, gzip(raw), encoding = "gzip"), true)
        case("http_gzip_preserves_native_gzip", Fixture(nativeGzip, gzip(nativeGzip), encoding = "gzip"), true)
        val steamZip = zip(listOf("cloud-file" to raw))
        case("steam_zip_single_entry", Fixture(raw, steamZip), true)
        case("steam_gzip_single_layer", Fixture(raw, gzip(raw)), true)
        val equalLengthRaw = ByteArray(23) { 65 }
        val equalLengthGzip = gzip(equalLengthRaw)
        check(equalLengthGzip.size == equalLengthRaw.size) { "Equal-length gzip fixture changed" }
        case("steam_gzip_encoded_size_equals_raw_size", Fixture(equalLengthRaw, equalLengthGzip), true)
        case("steam_zip_preserves_native_gzip", Fixture(nativeGzip, zip(listOf("cloud-file" to nativeGzip))), true)
        case("http_gzip_then_steam_zip_larger_than_raw", Fixture(raw, gzip(steamZip), transmittedSize = steamZip.size, encoding = "gzip"), true)
        case("steam_header_cannot_override_identity", Fixture(raw, suppliedAcceptEncoding = "gzip"), true)
        val missing = Fixture(raw, appIdPresent = false, fileSizePresent = false, rawSizePresent = false,
            shaPresent = false, encryptedPresent = false, deletedPresent = false)
        case("metadata_unset_raw_exact", missing, true)
        case("metadata_unset_http_gzip_exact", missing.copy(wire = gzip(raw), encoding = "gzip"), true)
        case("metadata_unset_native_gzip_unchanged", missing.copy(raw = nativeGzip, wire = nativeGzip, expected = metadata(nativeGzip)), true)
        case("app_unset_raw_exact", Fixture(raw, appIdPresent = false), true)
        case("file_size_unset_raw_exact", Fixture(raw, fileSizePresent = false), true)
        case("raw_size_unset_raw_exact", Fixture(raw, rawSizePresent = false), true)
        case("sha_unset_raw_exact", Fixture(raw, shaPresent = false), true)
        case("encrypted_unset_raw_exact", Fixture(raw, encryptedPresent = false), true)
        case("delete_unset_raw_exact", Fixture(raw, deletedPresent = false), true)
        case("app_unset_steam_zip_complete_sizes_sha", Fixture(raw, steamZip, appIdPresent = false), true)
        case("steam_zip_file_size_unset_rejected", Fixture(raw, steamZip, fileSizePresent = false), false)
        case("steam_zip_raw_size_unset_rejected", Fixture(raw, steamZip, rawSizePresent = false), false)
        case("steam_zip_sha_unset_rejected", Fixture(raw, steamZip, shaPresent = false), false)
        case("steam_gzip_file_size_unset_rejected", Fixture(raw, gzip(raw), fileSizePresent = false), false)
        case("steam_gzip_raw_size_unset_rejected", Fixture(raw, gzip(raw), rawSizePresent = false), false)
        case("steam_gzip_sha_unset_rejected", Fixture(raw, gzip(raw), shaPresent = false), false)
        case("metadata_unset_zip_wrapper_rejected", missing.copy(wire = steamZip), false)
        case("metadata_unset_gzip_wrapper_rejected", missing.copy(wire = gzip(raw)), false)
        case("metadata_sha_mismatch", Fixture(raw, sha = ByteArray(20) { 1 }), false, true)
        case("metadata_raw_size_mismatch", Fixture(raw, rawSize = raw.size + 1), false, true)
        case("metadata_path_mismatch", Fixture(raw, expected = metadata(raw).copy(path = PATH + "_old")), false, true)
        case("metadata_app_mismatch", Fixture(raw, appId = 42), false, true)
        case("explicit_app_zero_rejected", Fixture(raw, appId = 0), false, true)
        case("explicit_raw_size_zero_rejected", Fixture(raw, rawSize = 0), false, true)
        case("explicit_empty_sha_rejected", Fixture(raw, sha = byteArrayOf()), false, true)
        case("encrypted_rejected", Fixture(raw, encrypted = true), false, true)
        case("deleted_rejected", Fixture(raw, deleted = true), false, true)
        case("zip_multiple_entries", Fixture(raw, zip(listOf("first" to raw, "second" to byteArrayOf(9)))), false)
        case("zip_directory_only", Fixture(raw, zip(listOf("directory/" to byteArrayOf()))), false)
        val bomb = zip(listOf("bomb" to ByteArray(1024 * 1024) { 65 }))
        case("zip_expands_beyond_manifest_limit", Fixture(raw, bomb), false)
        val zipped = zip(listOf("cloud-file" to raw))
        case("zip_truncated", Fixture(raw, zipped.copyOf(zipped.size / 2)), false)
        case("gzip_truncated", Fixture(raw, gzip(raw).let { it.copyOf(it.size - 3) }), false)
        case("steam_zip_stored_single_entry", Fixture(raw, zip(listOf("cloud-file" to raw), stored = true)), true)
        case("zip_crc_tampered", Fixture(raw, corruptZipCrc(zipped)), false)
        val corruptGzip = gzip(raw).also { it[it.size - 8] = (it[it.size - 8].toInt() xor 1).toByte() }
        case("steam_gzip_crc_tampered", Fixture(raw, corruptGzip), false)
        case("http_gzip_crc_tampered", Fixture(raw, corruptGzip, encoding = "gzip"), false)
        val garbage = byteArrayOf(0x21, 0x22, 0x23, 0x24)
        case("zip_appended_garbage", Fixture(raw, zipped + garbage), false)
        case("steam_gzip_appended_garbage", Fixture(raw, gzip(raw) + garbage), false)
        case("http_gzip_appended_garbage", Fixture(raw, gzip(raw) + garbage, encoding = "gzip"), false)
        case("zip_forged_eocd_after_payload", Fixture(raw, zipped + garbage + zipped.copyOfRange(zipped.size - 22, zipped.size)), false)
        case("zip_hidden_local_entry", Fixture(raw, zipWithHiddenLocalEntry(zipped)), false)
        case("steam_gzip_concatenated_empty_member", Fixture(raw, gzip(raw) + gzip(byteArrayOf())), false)
        case("http_gzip_concatenated_empty_member", Fixture(raw, gzip(raw) + gzip(byteArrayOf()), encoding = "gzip"), false)
        case("steam_gzip_then_zip_nested_rejected", Fixture(raw, gzip(zipped)), false)
        case("steam_zip_then_gzip_nested_rejected", Fixture(raw, zip(listOf("cloud-file" to gzip(raw)))), false)
        case("unknown_content_encoding", Fixture(raw, gzip(raw), encoding = "br"), false)
        case("unknown_encoding_rejected_even_when_raw_exact", Fixture(raw, encoding = "br"), false)
        case("multiple_encoding_headers_raw_exact_rejected", Fixture(raw, encoding = "identity", extraEncodings = listOf("gzip")), false)
        case("comma_encoding_raw_exact_rejected", Fixture(raw, encoding = "identity, gzip"), false)
        case("duplicate_gzip_encoding_headers_rejected", Fixture(raw, gzip(raw), encoding = "gzip", extraEncodings = listOf("gzip")), false)
        case("comma_duplicate_gzip_encoding_rejected", Fixture(raw, gzip(raw), encoding = "gzip, gzip"), false)
        case("unknown_transport_wrapper", Fixture(raw, ByteArray(17) { 7 }), false)
        case("raw_wrong_hash", Fixture(raw, raw.copyOf().also { it[0] = 33 }), false)
        case("raw_wrong_size", Fixture(raw, raw + byteArrayOf(9)), false)
        case("http_gzip_wrong_decoded_bytes", Fixture(raw, gzip(raw + byteArrayOf(9)), encoding = "gzip"), false)
        val tooLarge = metadata(raw).copy(size = CloudPaths.MAX_FILE_SIZE + 1)
        case("manifest_size_limit", Fixture(raw, expected = tooLarge, rawSize = (CloudPaths.MAX_FILE_SIZE + 1).toInt()), false, true)
        println("CLOUD_DOWNLOAD_RESULT cases=$cases assertions=$assertions failures=${failed.size} real_steam=false http=synthetic")
        check(failed.isEmpty()) { "Synthetic download cases failed: " + failed.joinToString(",") }
        println("CLOUD_DOWNLOAD_OK assertions=$assertions cases=$cases real_steam=false http=synthetic")
        return assertions
    }

    private suspend fun download(service: SteamCloudService, expected: CloudFile): ByteArray = service.download(PATH, expected)

    private fun gzip(bytes: ByteArray): ByteArray = ByteArrayOutputStream().also { out -> GZIPOutputStream(out).use { it.write(bytes) } }.toByteArray()
    private fun zip(entries: List<Pair<String, ByteArray>>, stored: Boolean = false): ByteArray = ByteArrayOutputStream().also { out ->
        ZipOutputStream(out).use { zip -> for ((name, bytes) in entries) {
            val entry = ZipEntry(name)
            if (stored) { entry.method = ZipEntry.STORED; entry.size = bytes.size.toLong(); entry.compressedSize = bytes.size.toLong(); entry.crc = CRC32().also { it.update(bytes) }.value }
            zip.putNextEntry(entry); zip.write(bytes); zip.closeEntry()
        } }
    }.toByteArray()

    private fun u32(bytes: ByteArray, offset: Int): Int = (0..3).fold(0) { value, i -> value or ((bytes[offset + i].toInt() and 255) shl (8 * i)) }
    private fun putU32(bytes: ByteArray, offset: Int, value: Int) { for (i in 0..3) bytes[offset + i] = (value ushr (8 * i)).toByte() }
    private fun corruptZipCrc(source: ByteArray): ByteArray = source.copyOf().also { bytes ->
        val directory = u32(bytes, bytes.size - 6)
        val corrupt = u32(bytes, directory + 16) xor 1
        putU32(bytes, directory + 16, corrupt)
        if (bytes[6].toInt() and 8 != 0) putU32(bytes, directory - 12, corrupt) else putU32(bytes, 14, corrupt)
    }
    private fun zipWithHiddenLocalEntry(source: ByteArray): ByteArray {
        val directory = u32(source, source.size - 6)
        val hiddenArchive = zip(listOf("hidden" to byteArrayOf(9)))
        val hidden = hiddenArchive.copyOfRange(0, u32(hiddenArchive, hiddenArchive.size - 6))
        return (source.copyOfRange(0, directory) + hidden + source.copyOfRange(directory, source.size)).also { bytes ->
            putU32(bytes, bytes.size - 6, directory + hidden.size)
        }
    }

    private class ReplyTransport(private val fixture: Fixture) : SteamCloudRpc {
        override val cellId = 0
        var calls = 0
        var lastPath = ""
        override suspend fun <T : GeneratedMessage.Builder<T>> send(method: CloudRpcMethod, responseType: Class<T>, request: GeneratedMessage): ServiceMethodResponse<T> {
            check(method == CloudRpcMethod.DOWNLOAD) { "Unexpected synthetic RPC method" }; calls++
            lastPath = (request as CCloud_ClientFileDownload_Request).filename
            val messageType = responseType.enclosingClass.asSubclass(AbstractMessage::class.java)
            val wire = ClientMsgProtobuf<T>(messageType, EMsg.ServiceMethodResponse)
            wire.protoHeader.eresult = EResult.OK.code()
            val body = wire.body as CCloud_ClientFileDownload_Response.Builder
            if (fixture.appIdPresent) body.appid = fixture.appId
            if (fixture.fileSizePresent) body.fileSize = fixture.transmittedSize
            if (fixture.rawSizePresent) body.rawFileSize = fixture.rawSize
            if (fixture.shaPresent) body.shaFile = ByteString.copyFrom(fixture.sha)
            if (fixture.encryptedPresent) body.encrypted = fixture.encrypted
            if (fixture.deletedPresent) body.isExplicitDelete = fixture.deleted
            body.useHttps = true; body.urlHost = "synthetic.invalid"; body.urlPath = "/download?token=" + SECRET_QUERY
            body.addRequestHeaders(CCloud_ClientFileDownload_Response.HTTPHeaders.newBuilder().setName("Authorization").setValue(SECRET_HEADER))
            fixture.suppliedAcceptEncoding?.let { body.addRequestHeaders(CCloud_ClientFileDownload_Response.HTTPHeaders.newBuilder().setName("Accept-Encoding").setValue(it)) }
            return ServiceMethodResponse(messageType, PacketClientMsgProtobuf(EMsg.ServiceMethodResponse, wire.serialize()))
        }
    }

    private class SyntheticHttp(private val fixture: Fixture) : Call.Factory {
        var calls = 0
        var closed = false
        override fun newCall(request: Request): Call {
            calls++
            expect(request.method == "GET", "Synthetic download HTTP method changed")
            expect(request.header("Authorization") == SECRET_HEADER, "Steam request header was lost")
            expect(request.headers.values("Accept-Encoding") == listOf("identity"), "Steam header overrode identity transport request")
            return object : Call {
                override fun request() = request
                override fun execute(): Response {
                    val delegate = fixture.wire.toResponseBody()
                    val tracked = object : okhttp3.ResponseBody() {
                        override fun contentType() = delegate.contentType()
                        override fun contentLength() = delegate.contentLength()
                        override fun source() = delegate.source()
                        override fun close() { closed = true; delegate.close() }
                    }
                    return Response.Builder().request(request).protocol(Protocol.HTTP_1_1).code(200).message("OK").body(tracked)
                        .apply {
                            fixture.encoding?.let { addHeader("Content-Encoding", it) }
                            fixture.extraEncodings.forEach { addHeader("Content-Encoding", it) }
                        }.build()
                }
                override fun enqueue(responseCallback: Callback) { error("Synthetic async HTTP is unavailable") }
                override fun cancel() {}
                override fun isExecuted() = false
                override fun isCanceled() = false
                override fun timeout() = Timeout.NONE
                override fun <T : Any> tag(type: kotlin.reflect.KClass<T>): T? = null
                override fun <T> tag(type: Class<out T>): T? = null
                override fun <T : Any> tag(type: kotlin.reflect.KClass<T>, computeIfAbsent: () -> T): T = computeIfAbsent()
                override fun <T : Any> tag(type: Class<T>, computeIfAbsent: () -> T): T = computeIfAbsent()
                override fun clone(): Call = this
            }
        }
    }
}
