package com.sync.cinderbox.cloud.network.steam

import com.google.protobuf.GeneratedMessage
import `in`.dragonbra.javasteam.rpc.service.Cloud
import `in`.dragonbra.javasteam.steam.handlers.steamunifiedmessages.SteamUnifiedMessages
import `in`.dragonbra.javasteam.steam.handlers.steamunifiedmessages.callback.ServiceMethodResponse

/** Raw replies are retained because JavaSteam's cloud convenience methods discard EResult. */
internal interface SteamCloudRpc {
    val cellId: Int

    suspend fun <T : GeneratedMessage.Builder<T>> send(
        method: CloudRpcMethod, responseType: Class<T>, request: GeneratedMessage
    ): ServiceMethodResponse<T>
}

internal enum class CloudRpcMethod(val wireName: String) {
    LIST("Cloud.GetAppFileChangelist#1"),
    DOWNLOAD("Cloud.ClientFileDownload#1"),
    BEGIN_BATCH("Cloud.BeginAppUploadBatch#1"),
    BEGIN_FILE("Cloud.ClientBeginFileUpload#1"),
    COMMIT_FILE("Cloud.ClientCommitFileUpload#1"),
    COMPLETE_BATCH("Cloud.CompleteAppUploadBatchBlocking#1")
}

internal class JavaSteamCloudRpc(private val manager: SteamClientManager) : SteamCloudRpc {
    override val cellId: Int get() = checkNotNull(manager.client.cellID) { "Steam cell ID unavailable" }

    override suspend fun <T : GeneratedMessage.Builder<T>> send(
        method: CloudRpcMethod, responseType: Class<T>, request: GeneratedMessage
    ): ServiceMethodResponse<T> {
        val unified = checkNotNull(manager.client.getHandler(SteamUnifiedMessages::class.java)) {
            "Steam unified-message handler unavailable"
        }
        // Register the generated response dispatcher before sending a raw request.
        unified.createService(Cloud::class.java)
        return unified.sendMessage<T, T>(responseType, method.wireName, request).await()
    }
}
