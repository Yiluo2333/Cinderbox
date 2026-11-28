# Isolated Steam network closure

This Kotlin module supplies the new host's cloud process with Steam credential,
QR, Guard and saved-session authentication plus the four standard files in each
Stardew Valley farm. It is a deliberately small extraction from Cinderbox
Companion, not a second Android application or a merge of Companion's UI,
download manager, mod browser or AndroidX stack.

Build and run safe local checks from the workspace:

    python -B Cinderbox-Cloud/tools/build_cloud_network.py --test

The builder compiles with Kotlin 2.2.21 and JDK 17 targeting Java 11, and emits
build/network.jar plus build/runtime-jars.json. The manifest records every
resolved runtime JAR and SHA-256, rejects duplicate classes, and contains no new
AndroidX classes. Missing compiler artifacts are downloaded into .tooling with
Maven checksum verification. The core-compile.jar is a compile-only copy of
cloud-core's main sources; the host must package one actual cloud-core build.

## Host integration

Construct NetworkFacade only in the new application's :cloud process. Give it a
new state directory beneath the current app's filesDir or noBackupFilesDir. The
facade initializes OkHttp's Android platform explicitly in that process. Keep
the host's existing AndroidX Startup provider rather than adding another one.

JavaSteam 1.8.0's Android transport uses the SpongyCastle SC provider. The
closure therefore includes the Companion-pinned core/prov 1.58.0.0 JARs and
eagerly initializes the real provider before constructing the Steam manager.
A local crypto smoke check runs JavaSteam's actual AES, HMAC and RSA-OAEP
helpers, including rejection of a modified encrypted packet. Its Java 17
runner opens the JVM entropy-provider package for this legacy provider; that
test-only option is not an Android runtime setting.

Listener callbacks run on worker threads. Marshal UI changes to Android's main
thread. Authentication methods return immediately; listFarmFiles, download and
upload block and must run on a worker. onAuth may immediately start a transfer.
CloudFile is a top-level Java-visible type with getters for path, sha1, size,
timestamp (milliseconds), farm and baseName. Authentication and transfer errors
never log credentials, tokens, QR URLs, Guard codes or full response payloads.

The session uses a new AndroidKeyStore AES-GCM alias and an AtomicFile envelope
under steam-network-v1. Passwords are never persisted. It never opens the host
or Companion login stores. Existing state is bound to its SteamID; sign out
before changing accounts. An exported RemoteStore adapter remains bound to its
original authenticated SteamID. Logout, cancel and close reject active cloud
transfers, so the host must serialize lifecycle changes with its work queue.

## Data contract

Only farm, farm_old, SaveGameInfo and SaveGameInfo_old are accepted beneath a
StardewValley/Saves/farm cloud directory. QuickSave, traversal, absolute paths,
control characters, backslashes, extra descendants and other files are rejected.
Existing full remote paths are preserved. New paths created by cloud-core use
the Companion-compatible %WinAppDataRoaming%StardewValley/Saves/ prefix.

Downloads preserve exact stored bytes, including game-level gzip compression.
They request identity transfer encoding and verify manifest SHA-1 and size.
Uploads send unchanged bytes, use no deletion operations, and verify the final
manifest hash and size. The network cap is 256 MiB per file; cloud-core applies
its narrower 64 MiB limit before a save transaction. HTTP calls have explicit
timeouts, but timeout does not imply a remote write was undone. After an unknown
write result, cloud-core must re-list and compare before retrying.

Local tests compile a Java consumer against every public facade method and run
pure JVM checks for standard/unsafe paths, gzip byte preservation, SHA-1/size,
bounded reads, authentication cancellation and stale Guard input. They do not
instantiate Android sessions, connect to Steam, open account data, use ADB or
change a device. Real Steam and Android-device behavior remains untested here.

## Attribution

SteamClientManager.kt, SteamAuthenticator.kt, AuthAttemptCoordinator.kt and
transport/StableWebSocketConnection.kt are adapted from Cinderbox Companion.
Its MIT license is reproduced in LICENSE.Companion. Protocol call sequencing
in SteamCloudService.kt is also adapted from that project; byte handling,
validation and lifecycle isolation are specific to this module.

runtime-jars.json identifies the pinned third-party runtime dependencies and
build/third-party-notices.zip. The notices archive contains the Companion MIT
license, upstream license texts retrieved from matching release tags, source
URLs and hashes, embedded JAR notices and cached Maven POM metadata. The host
packaging step must retain the notices archive as an APK asset.
