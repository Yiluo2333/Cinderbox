package com.sync.cinderbox.cloud.network.steam

import com.sync.cinderbox.cloud.network.CloudFile
import com.sync.cinderbox.cloud.network.CloudBytes
import com.sync.cinderbox.cloud.network.CloudDownloadBytes
import com.sync.cinderbox.cloud.network.CloudPaths
import com.google.protobuf.ByteString
import com.google.protobuf.GeneratedMessage
import `in`.dragonbra.javasteam.enums.EResult
import `in`.dragonbra.javasteam.enums.ESteamRealm
import `in`.dragonbra.javasteam.protobufs.steamclient.SteammessagesCloudSteamclient.*
import `in`.dragonbra.javasteam.steam.handlers.steamcloud.AppFileChangeList
import `in`.dragonbra.javasteam.steam.handlers.steamcloud.AppUploadBatchResponse
import `in`.dragonbra.javasteam.steam.handlers.steamcloud.FileDownloadInfo
import `in`.dragonbra.javasteam.steam.handlers.steamcloud.FileUploadInfo
import java.security.MessageDigest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/** Protocol calls adapted from Companion; returned bytes retain the manifest's game-file identity. */
class SteamCloudService internal constructor(private val rpc: SteamCloudRpc, private val http: Call.Factory) {
    constructor(manager: SteamClientManager, http: OkHttpClient) : this(JavaSteamCloudRpc(manager), http)

    companion object { const val APP_ID = 413150 }

    private suspend fun <T : GeneratedMessage.Builder<T>> body(
        method: CloudRpcMethod, responseType: Class<T>, request: GeneratedMessage
    ): T {
        val response = rpc.send(method, responseType, request)
        check(response.result == EResult.OK) { "Steam ${method.wireName} failed: ${response.result}" }
        return response.body
    }

    suspend fun list(): List<CloudFile> = withContext(Dispatchers.IO) {
        val response = AppFileChangeList(body(CloudRpcMethod.LIST, CCloud_GetAppFileChangelist_Response.Builder::class.java,
            CCloud_GetAppFileChangelist_Request.newBuilder().setAppid(APP_ID).setSyncedChangeNumber(0).build()))
        check(!response.isOnlyDelta) { "Steam returned only a delta instead of a complete cloud manifest" }
        response.files.mapNotNull { file ->
            val prefix = response.pathPrefixes.getOrNull(file.pathPrefixIndex) ?: ""
            val path = if (prefix.isEmpty()) file.filename else if (prefix.endsWith('/')) prefix + file.filename else prefix + "/" + file.filename
            val parts = CloudPaths.components(path) ?: return@mapNotNull null
            val sha = file.shaFile.joinToString("") { "%02x".format(it.toInt() and 255) }
            check(sha.matches(Regex("[0-9a-f]{40}"))) { "Cloud file has no valid SHA1" }
            val size = file.rawFileSize.toLong()
            check(size in 0..CloudPaths.MAX_FILE_SIZE) { "Cloud farm file exceeds size limit" }
            CloudFile(path, sha, size, file.timestamp.time, parts.first, parts.second)
        }.also { files -> check(files.map { it.path }.distinct().size == files.size) { "Duplicate cloud paths" } }
    }

    suspend fun download(path: String, expected: CloudFile): ByteArray = withContext(Dispatchers.IO) {
        val responseBody = body(CloudRpcMethod.DOWNLOAD, CCloud_ClientFileDownload_Response.Builder::class.java,
            CCloud_ClientFileDownload_Request.newBuilder().setAppid(APP_ID).setFilename(path)
                .setRealm(ESteamRealm.SteamGlobal.code()).setForceProxy(false).build())
        val info = FileDownloadInfo(responseBody)
        // FileDownloadInfo converts absent optional fields to defaults; retain protobuf presence for identity checks.
        val metadata = CloudDownloadBytes.requireMetadata(path, expected,
            if (responseBody.hasAppid()) info.appID else null,
            if (responseBody.hasFileSize()) info.fileSize else null,
            if (responseBody.hasRawFileSize()) info.rawFileSize else null,
            if (responseBody.hasShaFile()) info.shaFile else null, info.encrypted, info.isExplicitDelete)
        val protocol = if (info.useHttps) "https" else "http"
        val builder = Request.Builder().url("$protocol://${info.urlHost}${info.urlPath}").get()
        for (header in info.requestHeaders) builder.addHeader(header.name, header.value)
        builder.header("Accept-Encoding", "identity")
        http.newCall(builder.build()).execute().use { response ->
            check(response.isSuccessful) { "Steam file download failed: HTTP ${response.code}" }
            val body = checkNotNull(response.body) { "Steam returned an empty response body" }
            body.byteStream().use { input ->
                val wire = CloudBytes.readBounded(input, body.contentLength())
                CloudDownloadBytes.decode(wire, expected, metadata, response.headers.values("Content-Encoding"))
            }
        }
    }

    suspend fun upload(path: String, bytes: ByteArray) = withContext(Dispatchers.IO) {
        val digest = MessageDigest.getInstance("SHA-1").digest(bytes)
        val batch = AppUploadBatchResponse(body(CloudRpcMethod.BEGIN_BATCH, CCloud_BeginAppUploadBatch_Response.Builder::class.java,
            CCloud_BeginAppUploadBatch_Request.newBuilder().setAppid(APP_ID).setMachineName("Cinderbox-Cloud-Android")
                .addFilesToUpload(path).setClientId(0).setAppBuildId(0).build()))
        var fileCommitted = false
        try {
            val info = FileUploadInfo(body(CloudRpcMethod.BEGIN_FILE, CCloud_ClientBeginFileUpload_Response.Builder::class.java,
                CCloud_ClientBeginFileUpload_Request.newBuilder().setAppid(APP_ID).setFileSize(bytes.size)
                    .setRawFileSize(bytes.size).setFileSha(ByteString.copyFrom(digest))
                    .setTimeStamp(System.currentTimeMillis() / 1000).setFilename(path).setPlatformsToSync(-1)
                    .setCellId(rpc.cellId).setCanEncrypt(true).setIsSharedFile(false).setUploadBatchId(batch.batchID).build()))
            for (block in info.blockRequests) {
                val start = block.blockOffset.toLong()
                val length = block.blockLength.toLong()
                check(start >= 0 && length >= 0 && start + length <= bytes.size.toLong()) { "Invalid Steam upload block range" }
                val data = bytes.copyOfRange(start.toInt(), (start + length).toInt())
                val protocol = if (block.useHttps) "https" else "http"
                val builder = Request.Builder().url("$protocol://${block.urlHost}${block.urlPath}")
                    .put(data.toRequestBody("application/octet-stream".toMediaType()))
                for (header in block.requestHeaders) builder.addHeader(header.name, header.value)
                http.newCall(builder.build()).execute().use { response ->
                    check(response.isSuccessful) { "Steam upload block failed: HTTP ${response.code}" }
                }
            }
            check(body(CloudRpcMethod.COMMIT_FILE, CCloud_ClientCommitFileUpload_Response.Builder::class.java,
                CCloud_ClientCommitFileUpload_Request.newBuilder().setTransferSucceeded(true).setAppid(APP_ID)
                    .setFileSha(ByteString.copyFrom(digest)).setFilename(path).build()).fileCommitted) {
                "Steam did not commit the uploaded farm file"
            }
            fileCommitted = true
            completeBatch(batch.batchID, EResult.OK)
        } catch (error: Exception) {
            try { completeBatch(batch.batchID, EResult.Fail) }
            catch (_: Exception) { }
            throw IllegalStateException(if (fileCommitted) "Cloud file committed but batch confirmation failed; recheck remote before retry" else "Cloud upload failed; recheck remote before retry", error)
        }
    }

    private suspend fun completeBatch(batchId: Long, result: EResult) {
        body(CloudRpcMethod.COMPLETE_BATCH, CCloud_CompleteAppUploadBatch_Response.Builder::class.java,
            CCloud_CompleteAppUploadBatch_Request.newBuilder().setAppid(APP_ID).setBatchId(batchId)
                .setBatchEresult(result.code()).build())
    }
}
