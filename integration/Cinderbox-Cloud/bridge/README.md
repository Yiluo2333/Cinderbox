# Cinderbox CloudBridge

SMAPI mod for the renamed Android cloud package only. This module performs no network access and never edits the original save files.

## Build

Run './build.ps1' from this directory. The script runs the dependency-free console tests, builds the mod, and writes two packaging inputs to 'artifacts/': 'Cinderbox.CloudBridge.dll' and 'manifest.json'.

The default compiler is '../../.tools/dotnet/dotnet.exe' (SDK 10.0.404). Supply '-Dotnet' to select another .NET 10 SDK. The mod compiles against the actual deployed SMAPI 4.5.2.5 assemblies in '../evidence/deployed-runtime/smapi-internal/'. It needs neither an Android workload nor NuGet packages. Another reference directory can be selected with the MSBuild 'SmapiDirectory' property.

The net10.0 target is deliberate: the deployed SMAPI assembly targets .NET 10. Building against a guessed desktop SMAPI version would not validate this host's ABI.

## Activation and hard path gate

The mod obtains 'Android.App.Application.Context.PackageName' through the already loaded Mono.Android assembly. It subscribes to save events only for package 'com.sync.cinderbox'. The original package remains inactive.

At Entry, Saving, SaveCreating, Saved, and SaveCreated, it checks both the actual reflected 'StardewValley.Program.GetSavesFolder()' and actual 'StardewModdingAPI.Constants.SavesPath'. Both must resolve to the same exact allowlisted path:

- /sdcard/StardewValley/desktop/SavesCloud
- /sdcard/StardewValley/mobile/SavesCloud

The standard '/storage/emulated/0' alias is normalized to '/sdcard'. Dot segments, other storage roots, mismatched platforms, missing getters, and original Saves paths are refused.

Failure attempts atomic evidence publication at '/sdcard/StardewValley/CloudBridge/path-gate.json', then unconditionally invokes 'Environment.FailFast("Cinderbox Cloud save-path mismatch")'. Storage failure does not suppress termination. A normal mod exception is insufficient because SMAPI could isolate the mod and keep the game running.

## Account binding

Before starting the game, the host writes '/sdcard/StardewValley/<platform>/CloudContext.json' atomically:

~~~json
{ "schemaVersion": 1, "steamId": "unbound", "bindingGeneration": 7 }
~~~

'bindingGeneration' is a signed 64-bit nonnegative integer. A bound 'steamId' is a decimal Steam ID; 'unbound' is explicitly supported. Missing, malformed, incompatible, oversized, or linked context files result in an unbound generation-zero context.

The earliest Saving/SaveCreating callback freezes the complete context for its save transaction. Later context changes cannot assign that save to another account. Completion never reads a new context. Completion without a matching pre-save callback publishes nothing. The host must separately confirm unbound ownership and reject stale binding generations before upload.

## Snapshot contract

After Saved/SaveCreated, synchronous publication reads 'SavesCloud/<farm>/'. Current '<farm>' and 'SaveGameInfo' are required. Existing '<farm>_old' and 'SaveGameInfo_old' backups are included independently. Thus snapshots contain two to four standard files. QuickSave, other files, and subdirectories are excluded.

Each file is SHA256-hashed before copying. Files are flushed to a new staging directory and verified against both the copied bytes and a second source hash. A changing standard file set or content aborts publication. Directories and standard files with reparse/symlink attributes are refused. Farm names cannot contain traversal or path separators.

The final path is '/sdcard/StardewValley/<platform>/CloudSnapshots/<uuid>/'. A staging directory is named '.<uuid>.tmp' and contains no ready.json. After all files and ready.json.tmp are flushed, the staging directory is renamed to its final UUID, then readiness is atomically renamed to ready.json.

Example readiness record (length/hash values are illustrative):

~~~json
{
  "schemaVersion": 1,
  "snapshot": "00000000-0000-0000-0000-000000000001",
  "platform": "desktop",
  "farm": "Farm_123456789",
  "createdUtc": "2026-11-28T00:00:00+00:00",
  "steamId": "unbound",
  "bindingGeneration": 7,
  "files": [
    { "path": "Farm_123456789", "length": 123, "sha256": "<64 lowercase hexadecimal characters>" },
    { "path": "SaveGameInfo", "length": 45, "sha256": "<64 lowercase hexadecimal characters>" }
  ]
}
~~~

Only after ready.json exists does the mod send an explicit Android broadcast:

- Action: com.sync.cinderbox.SNAPSHOT_READY
- Component: com.sync.cinderbox/com.sync.cinderbox.cloud.CloudWakeReceiver
- String extras: platform, farm, snapshot

There is no shell fallback, implicit broadcast, credential transfer, upload, or restore in this mod. Broadcast failure leaves the durable snapshot for a later host scan. Duplicate Saved/SaveCreated callbacks consume one pending transaction once.

## Verified and pending

On 2026-11-28, build.ps1 completed with zero warnings/errors; all 16 console tests passed with zero skips. The Windows junction fallback exercised actual reparse-directory rejection. Tests cover package gating, both path sources, fatal dispatch even on evidence failure, standard scope and hashes, readiness ordering, two source-mutation stages, changing backup scope, account changes, unbound context, absent pre-save context, invalid paths, duplicate events, and failed-wake durability.

Static REA inspection confirmed complete metadata for the built mod and patched host. This does not establish Android runtime success. The user deferred game/runtime verification to a physical phone because MuMu fails in the existing MonoMod libc interop path. Real SMAPI event timing, reflected Android APIs, receiver wake, and a complete phone save/upload/restore cycle remain phone acceptance checks.
