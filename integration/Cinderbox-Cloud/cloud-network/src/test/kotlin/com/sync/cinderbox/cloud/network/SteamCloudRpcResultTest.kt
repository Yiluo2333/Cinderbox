package com.sync.cinderbox.cloud.network

import com.google.protobuf.AbstractMessage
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
import okhttp3.Call

/** Real serialized JavaSteam callbacks, synthetic transport, and no HTTP or Steam connection. */
internal object SteamCloudRpcResultTest {
    private var assertions = 0
    private fun expect(value: Boolean, message: String) { assertions++; check(value) { message } }
    private const val PATH = "%WinAppDataRoaming%StardewValley/Saves/Farm_12345/Farm_12345"

    suspend fun run(): Int {
        assertions = 0
        var httpCalls = 0
        val http = Call.Factory {
            httpCalls++
            error("RPC failure reached HTTP")
        }
        val nonOk = EResult.values().filter { it != EResult.OK }
        for (result in nonOk) {
            for (method in CloudRpcMethod.values()) {
                val rpc = ReplyTransport(method, result)
                val service = SteamCloudService(rpc, http)
                val error = try {
                    when (method) {
                        CloudRpcMethod.LIST -> service.list()
                        CloudRpcMethod.DOWNLOAD -> service.download(PATH, CloudFile(PATH, "0".repeat(40), 0, 0, "Farm_12345", "Farm_12345"))
                        else -> service.upload(PATH, byteArrayOf(1, 2, 3))
                    }
                    null
                } catch (failure: IllegalStateException) { failure }
                expect(error != null, "Non-OK $method/$result was accepted")
                val messages = generateSequence(error as Throwable?) { it.cause }.mapNotNull { it.message }.toList()
                expect(messages.any { it == "Steam ${method.wireName} failed: $result" },
                    "$method/$result did not fail at the actual RPC result: $messages")
                val expected = when (method) {
                    CloudRpcMethod.LIST -> listOf(CloudRpcMethod.LIST)
                    CloudRpcMethod.DOWNLOAD -> listOf(CloudRpcMethod.DOWNLOAD)
                    CloudRpcMethod.BEGIN_BATCH -> listOf(CloudRpcMethod.BEGIN_BATCH)
                    CloudRpcMethod.BEGIN_FILE -> listOf(CloudRpcMethod.BEGIN_BATCH, method, CloudRpcMethod.COMPLETE_BATCH)
                    CloudRpcMethod.COMMIT_FILE -> listOf(CloudRpcMethod.BEGIN_BATCH, CloudRpcMethod.BEGIN_FILE, method, CloudRpcMethod.COMPLETE_BATCH)
                    CloudRpcMethod.COMPLETE_BATCH -> listOf(CloudRpcMethod.BEGIN_BATCH, CloudRpcMethod.BEGIN_FILE, CloudRpcMethod.COMMIT_FILE, method, method)
                }
                expect(rpc.calls.map { it.first } == expected, "$method/$result continued into a later upload phase")
                if (method in listOf(CloudRpcMethod.BEGIN_FILE, CloudRpcMethod.COMMIT_FILE, CloudRpcMethod.COMPLETE_BATCH)) {
                    val cleanup = rpc.calls.last().second as CCloud_CompleteAppUploadBatch_Request
                    expect(cleanup.batchEresult == EResult.Fail.code(), "Failed batch cleanup claimed success")
                }
                if (method == CloudRpcMethod.COMPLETE_BATCH) {
                    expect(error!!.message!!.contains("committed but batch confirmation failed"),
                        "Batch rejection was reported as an uncommitted file or success")
                }
            }
        }
        expect(httpCalls == 0, "A rejected RPC performed HTTP work")

        val success = ReplyTransport()
        val service = SteamCloudService(success, http)
        expect(service.list().isEmpty(), "A genuinely successful complete empty manifest was rejected")
        service.upload(PATH, byteArrayOf(1, 2, 3))
        expect(success.calls.map { it.first } == listOf(CloudRpcMethod.LIST, CloudRpcMethod.BEGIN_BATCH,
            CloudRpcMethod.BEGIN_FILE, CloudRpcMethod.COMMIT_FILE, CloudRpcMethod.COMPLETE_BATCH), "Successful RPC sequence changed")
        val batchRequest = success.calls[1].second as CCloud_BeginAppUploadBatch_Request
        expect(batchRequest.filesToDeleteCount == 0 && batchRequest.filesToUploadList == listOf(PATH), "Upload batch deleted files or changed path")
        val fileRequest = success.calls[2].second as CCloud_ClientBeginFileUpload_Request
        expect(fileRequest.fileSize == 3 && fileRequest.rawFileSize == 3 && fileRequest.uploadBatchId == 7L, "Upload byte sizes or batch changed")
        val completion = success.calls.last().second as CCloud_CompleteAppUploadBatch_Request
        expect(completion.batchEresult == EResult.OK.code() && completion.batchId == 7L, "Successful blocking batch acknowledgement changed")
        println("CLOUD_RPC_RESULT_OK assertions=$assertions non_ok_results=${nonOk.size} endpoints=${CloudRpcMethod.values().size} real_steam=false http=false")
        return assertions
    }

    private class ReplyTransport(private val failMethod: CloudRpcMethod? = null, private val failure: EResult = EResult.Fail) : SteamCloudRpc {
        override val cellId = 0
        val calls = mutableListOf<Pair<CloudRpcMethod, GeneratedMessage>>()

        override suspend fun <T : GeneratedMessage.Builder<T>> send(
            method: CloudRpcMethod, responseType: Class<T>, request: GeneratedMessage
        ): ServiceMethodResponse<T> {
            calls += method to request
            val messageType = responseType.enclosingClass.asSubclass(AbstractMessage::class.java)
            val wire = ClientMsgProtobuf<T>(messageType, EMsg.ServiceMethodResponse)
            wire.protoHeader.eresult = (if (method == failMethod) failure else EResult.OK).code()
            when (val body = wire.body) {
                is CCloud_BeginAppUploadBatch_Response.Builder -> body.batchId = 7
                is CCloud_ClientCommitFileUpload_Response.Builder -> body.fileCommitted = true
            }
            return ServiceMethodResponse(messageType, PacketClientMsgProtobuf(EMsg.ServiceMethodResponse, wire.serialize()))
        }
    }
}
