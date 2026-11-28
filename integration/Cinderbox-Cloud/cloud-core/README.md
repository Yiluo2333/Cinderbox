# Cinderbox Cloud sync core

Pure Java 11 source, with no Android, UI or network-library dependency. Build and run fake-remote tests with `powershell -File cloud-core/build.ps1`. The script creates `build/cloud-core.jar` from main classes only; test classes are separate. All test data is generated in temporary directories and removed after the run. It never contacts Steam or a device.

## Public API

Package: `com.sync.cinderbox.cloud.core`. All types are top-level public classes/interfaces.

```java
CloudSyncCore core = new CloudSyncCore(stateRoot, savesCloudRoot, steamId, platform);
Result r = core.syncFarm(farm, ConflictPolicy.ABORT, remoteStore);
Result saved = core.syncSnapshot(farm, immutableSavedEventDirectory, ConflictPolicy.ABORT, remoteStore);
List<String> localFarms = core.listFarmNames();
List<String> backups = core.listBackups(farm);
Result restored = core.restoreBackup(farm, backups.get(0));
int recovered = core.recover();
List<String> pendingIds = core.pendingJobIds(farm);
Result retried = core.retryPending(farm, ConflictPolicy.ABORT, remoteStore);
```

`syncFarm`, `syncSnapshot`, and `retryPending` throw `Exception` so network failures remain visible. Recovery, listing and local restore throw `IOException`. The constructor validates its arguments and throws `IllegalArgumentException`. `platform` is exactly `desktop` or `mobile`; `steamId` is a nonzero decimal SteamID. State/saves roots must not overlap.

`RemoteStore.list()` returns `Map<String, RemoteFile>` keyed by each original Steam path. `RemoteFile(path, sha1, size, timestamp)` takes a 40-character SHA-1 hex string and longs for size/timestamp. **Both metadata and `download` must refer to the exact stored raw bytes. Do not transparently decompress downloads.** `upload` must commit its bytes before returning, because the core verifies metadata and downloads the committed content. The core preserves existing Windows/Linux/Mac paths. New farms use `%WinAppDataRoaming%StardewValley/Saves/<farm>/<file>`.

`Result` exposes final `status`, `message`, `changedFiles`, `transactionId`. Status is `NO_CHANGES`, `UPLOADED`, `DOWNLOADED`, or `CONFLICT`. Backup restoration returns `DOWNLOADED` with a restore-specific message. Policies are `ABORT`, `LOCAL_WINS`, `REMOTE_WINS`. Initial differing farms and two-sided changes require an explicit winning policy. Different-content duplicate remote paths are always reported as conflicts, even with a winning policy.

## Host lifecycle contract

- The host must hold its game lifecycle lock for `recover`, `syncFarm`, offline `retryPending`, and `restoreBackup`; they must complete before launching the game. A recovery exception blocks launch. Live-save hash checks detect changes but cannot replace the host lifecycle lock.
- `syncSnapshot` accepts a completed immutable event snapshot containing the farm's standard files directly. It copies those bytes into private state before networking. It never reads live files for its upload payload and never restores live files. A remote-winning decision is deferred as `CONFLICT` until offline reconciliation.
- Standard files are the farm-named main file, `SaveGameInfo`, and their `_old` counterparts. A nonempty farm requires both main and info. QuickSave, arbitrary sidecars and nested files are never cloud payloads. Unrelated current local files are preserved by downloads/restores.
- State, immutable snapshots, before/after cloud backups, restore staging, journals, queue and baselines live under `stateRoot/<SteamID>/<platform>/<farm>/`. The injected `savesRoot/<farm>` is the only live directory the core may replace. Original save roots must be excluded by the host's path gate.

## Persistence and failure behavior

Jobs are persisted before network access, have private immutable snapshots and monotonic IDs, and retain failed/conflicting state. `retryPending` reuses the original snapshot. A partial upload is resumable only while every observed cloud file is at a known baseline hash or the intended upload hash; other changes stop writes. A newer successfully reconciled job supersedes older pending snapshots so they cannot later roll back newer progress. Files/history are retained for audit; no retention policy deletes them automatically.

Cloud writes have verified before backups, a fresh cloud comparison immediately before each write, metadata/content read-back afterward, and a final checked backup. Steam does not provide a compare-and-swap transaction through this interface: a concurrent writer between the last check and upload cannot be excluded. External Steam/cloud clients must therefore also be idle during user-directed writes.

Downloads are a **recoverable directory transaction**, not a cross-filesystem atomic rename. The complete prior directory and baseline, replacement files and an fsynced journal are prepared privately; a failure rolls the directory and baseline back. Process death before journal completion is recovered by `recover()` on the next launch, including restoration of directory absence. Keep the game stopped until this process succeeds. Backup restore uses the same journal, verifies the selected backup, backs up current files first and invalidates the baseline after restoring.

Remote/local deletion is never propagated automatically, and the interface intentionally has no delete operation. Maximum standard file size is 64 MiB. Each standard snapshot is held in memory; typical Stardew saves are expected to fit the host's available heap. Backups and snapshots currently require manual retention management.
