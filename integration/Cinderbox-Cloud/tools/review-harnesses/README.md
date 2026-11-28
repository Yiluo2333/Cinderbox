# Local host and runtime review harnesses

Run from any directory using Python and the workspace's pinned JDK/Android SDK:

    python -B Cinderbox-Cloud/tools/review-harnesses/run_runtime_review.py
    python -B Cinderbox-Cloud/tools/review-harnesses/run_paths_review.py
    python -B Cinderbox-Cloud/tools/review-harnesses/run_hooks_review.py

Each script discovers the project root, generates its test-only Java sources
beneath build/review-harnesses and compiles current production source directly.
The build only packages cloud-android/src and cloud-core/src/main/java, so these
fixtures are not APK inputs. These scripts never use ADB, a device, a Steam
account or a real remote cloud store.

The current local checks are:

* Runtime: 42 assertions using actual CloudRuntime and cloud-core, simulated
  Android/preferences/network/database objects and temporary saves. CloudPaths
  is a test double here. SQLite durability and IPC are not exercised; the
  restore checks verify that a failed restore preserves pending delivery states
  and that reconciliation follows a successful restore.
* Paths: 36 assertions using actual CloudPaths and real local NIO FileLocks,
  with Android context/assets/JSON substitutes and temporary files. It verifies
  lock exclusion, launch tickets, setup/preflight/claim transitions and cancel
  behavior. It does not emulate two Android processes or Android filesystems.
* Hooks: 31 assertions using actual CloudHooks and CloudPaths with simulated
  Android Activity lifecycle/focus events. It verifies entry authorization,
  lock retention across pause/stop/cloud UI, configuration recreation, native
  dialog/no-op cleanup and rejection of late or restored game entry. It does
  not run DEX injection, Mono or the native game's Activity methods.

The game entry hook must be injected before the original native MainActivity
onCreate call. Without a valid local launch flow it throws before native game
initialization. Process death therefore requires restarting via the launcher;
it does not transparently restore a game Activity. A delayed native launch
after its cancel/focus cleanup is rejected and may require another Play click.

Reviewed results and source hashes are retained in evidence/host-hook-and-lease-review.json
and evidence/cloud-{runtime,paths,hooks}-review.json. These local assertions do
not establish real-device gameplay or Steam synchronization success.

Scheduling has a separate focused harness:

    python -B Cinderbox-Cloud/tools/review-harnesses/run_schedule_review.py --phase fixed

It compiles the actual CloudRuntime, SnapshotQueueGate and core with independent
JobScheduler/SharedPreferences substitutes. Eleven cases and 25 assertions cover
rejected return codes, sanitized exceptions, null services, durable pending and
outcome records, persistence failures, fixed-ID retries and truthful status/UI
responses. The baseline evidence was captured before the scheduling fix and
fails all eleven cases. A modeled preferences restart is not an Android process
death, reboot, SQLite durability or real-device job execution test. Evidence is
in evidence/cloud-schedule-review-{baseline,fixed}.json.

Runtime, IPC, queue and scheduling runners accept an optional `--output` result
JSON path. Use a new release-specific evidence directory when rerunning current
source, instead of replacing retained release evidence. For example:

    python -B tools/review-harnesses/run_runtime_review.py --output evidence/cloud4-runtime-regression/runtime/result.json
    python -B tools/review-harnesses/run_ipc_review.py --output evidence/cloud4-runtime-regression/ipc/result.json
    python -B tools/review-harnesses/run_queue_review.py --label cloud4 --output evidence/cloud4-runtime-regression/queue/result.json
    python -B tools/review-harnesses/run_schedule_review.py --phase fixed --output evidence/cloud4-runtime-regression/schedule/result.json

The IPC runner additionally checks the actual Runtime dispatch of an ordinary
QR request to `loginQr` and an explicit `refresh=true` request to
`refreshLoginQr`. A later ordinary request must not inherit a refresh flag, and
queued requests must retain their copied flag when the caller mutates the
original Bundle. Its facade remains a test double: authentication concurrency
and real Steam behavior require their separate facade and device checks.
