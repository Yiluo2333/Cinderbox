package com.sync.cinderbox.cloud.network

/** Immutable metadata for canonical game-file bytes; a game's own compression is preserved. */
data class CloudFile(
    val path: String, val sha1: String, val size: Long, val timestamp: Long,
    val farm: String, val baseName: String
)

internal object CloudPaths {
    const val MAX_FILE_SIZE = 256L * 1024 * 1024
    fun components(path: String): Pair<String, String>? {
        if (path.isEmpty() || path.length > 2048 || path.any { it.isISOControl() } || '\\' in path || ':' in path || path.startsWith('/')) return null
        val parts = path.split('/')
        if (parts.any { it.isBlank() || it == "." || it == ".." }) return null
        val index = parts.lastIndexOf("Saves")
        if (index < 1 || index + 3 != parts.size || !parts[index - 1].endsWith("StardewValley")) return null
        val farm = parts[index + 1]
        val file = parts[index + 2]
        if (farm.equals("Quicksave", true) || farm.length > 255) return null
        if (file !in setOf(farm, "${farm}_old", "SaveGameInfo", "SaveGameInfo_old")) return null
        return farm to file
    }
    fun requireValid(path: String): Pair<String, String> = requireNotNull(components(path)) {
        "Only standard Stardew Valley farm files can be synchronized"
    }
}
