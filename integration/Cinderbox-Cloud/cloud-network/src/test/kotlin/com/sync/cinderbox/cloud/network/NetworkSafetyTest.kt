package com.sync.cinderbox.cloud.network

import com.sync.cinderbox.cloud.network.steam.AuthAttemptCoordinator
import com.sync.cinderbox.cloud.network.steam.AuthAttemptKind
import com.sync.cinderbox.cloud.network.steam.AuthAttemptToken
import com.sync.cinderbox.cloud.network.steam.PendingDeviceConfirmationChoice
import com.sync.cinderbox.cloud.network.steam.PendingTwoFactorChallenge
import com.sync.cinderbox.cloud.network.steam.pollingIntervalMillis
import com.sync.cinderbox.cloud.network.steam.shouldIgnoreTransportDisconnect
import java.io.ByteArrayOutputStream
import java.util.zip.GZIPOutputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.runBlocking

/** No Android session, device, account data, or network is used. */
object NetworkSafetyTest {
    private var assertions = 0
    private fun expect(value: Boolean, message: String) { assertions++; check(value) { message } }
    private inline fun <reified T : Throwable> fails(action: () -> Unit) {
        assertions++
        try { action() } catch (error: Throwable) { check(error is T) { error.toString() }; return }
        error("Expected " + T::class.java.simpleName)
    }

    @JvmStatic fun main(args: Array<String>) = runBlocking {
        val root = "%WinAppDataRoaming%StardewValley/Saves/"
        val farm = "Farm_12345"
        for (name in listOf(farm, farm + "_old", "SaveGameInfo", "SaveGameInfo_old")) {
            val path = root + farm + "/" + name
            expect(CloudPaths.components(path) == (farm to name), "Canonical standard file rejected")
            expect(CloudPaths.requireValid(path) == (farm to name), "Validated components changed")
        }
        expect(CloudPaths.components("%LinuxHome%/.config/StardewValley/Saves/" + farm + "/" + farm) == (farm to farm), "Linux token path rejected")
        expect(CloudPaths.components("%MacAppSupport%/StardewValley/Saves/" + farm + "/SaveGameInfo") == (farm to "SaveGameInfo"), "Mac token path rejected")
        val invalid = listOf(
            "", "/" + root + farm + "/" + farm, "C:/StardewValley/Saves/" + farm + "/" + farm,
            root + farm + "\\" + farm, root + "../" + farm + "/" + farm, root + "./" + farm,
            root + "/" + farm + "/" + farm, root + farm + "/", root + farm + "/extra/" + farm,
            root + farm + "/config.json", root + farm + "/QuickSave", root + "QuickSave/SaveGameInfo",
            root + "quicksave/SaveGameInfo", root + farm + "/SaveGameInfo\u0000",
            root + farm + "/SaveGameInfo\n", root + " \t/SaveGameInfo",
            root + "x".repeat(256) + "/SaveGameInfo", "x".repeat(2049),
            "%WinAppDataRoaming%NotStardew/Saves/" + farm + "/" + farm
        )
        for (path in invalid) {
            expect(CloudPaths.components(path) == null, "Unsafe/nonstandard path accepted: " + path)
            fails<IllegalArgumentException> { CloudPaths.requireValid(path) }
        }

        val xml = "<SaveGame><farmName>Cloud</farmName></SaveGame>".toByteArray()
        val zipped = ByteArrayOutputStream().also { out -> GZIPOutputStream(out).use { it.write(xml) } }.toByteArray()
        val read = CloudBytes.readBounded(zipped.inputStream(), -1, 1024)
        expect(read.contentEquals(zipped), "Compressed Steam bytes were transformed")
        expect(!read.contentEquals(xml), "Game compression was implicitly removed")
        expect(CloudBytes.matches(read, CloudBytes.sha1(zipped), zipped.size.toLong()), "Raw manifest check failed")
        expect(!CloudBytes.matches(read, CloudBytes.sha1(xml), xml.size.toLong()), "Decompressed identity unexpectedly accepted")
        expect(!CloudBytes.matches(read, "0".repeat(40), read.size.toLong()), "Incorrect SHA1 accepted")
        expect(!CloudBytes.matches(read, CloudBytes.sha1(read), read.size.toLong() + 1), "Incorrect size accepted")
        expect(CloudBytes.sha1(byteArrayOf()) == "da39a3ee5e6b4b0d3255bfef95601890afd80709", "SHA1 reference mismatch")
        expect(CloudBytes.readBounded(byteArrayOf().inputStream(), 0, 0).isEmpty(), "Empty file rejected")
        fails<IllegalStateException> { CloudBytes.readBounded(byteArrayOf(1).inputStream(), 2, 1) }
        fails<IllegalStateException> { CloudBytes.readBounded(byteArrayOf(1, 2).inputStream(), -1, 1) }
        fails<IllegalArgumentException> { CloudBytes.readBounded(byteArrayOf().inputStream(), 0, -1) }

        val coordinator = AuthAttemptCoordinator()
        val firstJob = Job()
        val first = checkNotNull(coordinator.tryBegin(AuthAttemptKind.CREDENTIALS, firstJob))
        expect(coordinator.isActive(first.id), "First auth attempt inactive")
        expect(coordinator.tryBegin(AuthAttemptKind.QR, Job()) == null, "Overlapping auth accepted")
        expect(!coordinator.finish(AuthAttemptToken(first.id + 1, first.kind, firstJob)), "Foreign finish accepted")
        expect(coordinator.cancelActive(AuthAttemptKind.QR) == null, "Wrong-kind cancellation accepted")
        var calls = 0
        expect(coordinator.runIfActive(first.id) { calls++ }, "Active work rejected")
        expect(coordinator.runIfActiveOn(first.id, Dispatchers.Default) { calls++ }, "Dispatched active work rejected")
        expect(calls == 2, "Active work not executed once")
        expect(coordinator.cancelActive(AuthAttemptKind.CREDENTIALS) == first, "Active cancellation mismatch")
        expect(firstJob.isCancelled, "Cancelled auth job remained active")
        expect(!coordinator.runIfActive(first.id) { calls++ }, "Stale auth work executed")
        expect(!coordinator.runIfActiveOn(first.id, Dispatchers.Default) { calls++ }, "Dispatched stale auth executed")
        val second = checkNotNull(coordinator.tryBegin(AuthAttemptKind.QR, Job()))
        expect(second.id > first.id, "Attempt IDs reused")
        expect(!coordinator.finish(first), "Old attempt cleared replacement")
        expect(coordinator.isActive(second.id), "Replacement auth cleared")
        expect(coordinator.finish(second), "Current auth finish failed")
        val stopped = Job().also { it.cancel() }
        expect(coordinator.tryBegin(AuthAttemptKind.QR, stopped) == null, "Inactive auth job accepted")

        val codes = PendingTwoFactorChallenge()
        val code = codes.awaitCode(10)
        fails<IllegalStateException> { codes.awaitCode(11) }
        expect(!codes.submit(11, "12345"), "Another attempt supplied Guard code")
        expect(!codes.submit(10, "  "), "Blank Guard code accepted")
        expect(codes.submit(10, " 12345 "), "Current Guard code rejected")
        expect(code.join() == "12345", "Guard code was not trimmed")
        expect(!codes.submit(10, "99999"), "Duplicate Guard code accepted")
        val cancelledCode = codes.awaitCode(12)
        expect(!codes.cancel(10), "Stale cancellation affected Guard input")
        expect(codes.cancel(12) && cancelledCode.isCancelled, "Guard cancellation failed")
        val choices = PendingDeviceConfirmationChoice()
        val choice = choices.awaitChoice(20)
        expect(!choices.submit(21, true), "Another attempt supplied device choice")
        expect(choices.submit(20, false), "Code fallback rejected")
        expect(!choice.join(), "Device choice inverted")
        val cancelledChoice = choices.awaitChoice(22)
        expect(choices.cancel(22) && cancelledChoice.isCancelled, "Device choice cancellation failed")
        expect(pollingIntervalMillis(0f) == 1000L && pollingIntervalMillis(Float.NaN) == 1000L, "Invalid polling interval not bounded")
        expect(pollingIntervalMillis(0.001f) == 1L && pollingIntervalMillis(2f) == 2000L, "Polling interval units wrong")
        expect(shouldIgnoreTransportDisconnect(true, false), "Fallback transport disconnect not ignored")
        expect(!shouldIgnoreTransportDisconnect(true, true), "User logout disconnect ignored")
        expect(!shouldIgnoreTransportDisconnect(false, false), "Network loss ignored")
        assertions += SteamCloudRpcResultTest.run()
        assertions += SteamCloudDownloadTest.run()
        println("NETWORK_SAFETY_OK assertions=" + assertions + " real_steam=false android_device=false")
    }
}
