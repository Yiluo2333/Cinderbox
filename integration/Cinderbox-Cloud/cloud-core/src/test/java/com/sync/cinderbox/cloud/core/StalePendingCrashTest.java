package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Reconstructs the exact durable queue states at two interrupted reconciliation boundaries. */
public final class StalePendingCrashTest {
    private static final String FARM = "Tester_123456", ACCOUNT = "76561198000000001";
    private static int assertions;

    public static void main(String[] args) throws Exception {
        int count = run();
        System.out.println("PASS StalePendingCrashTest: " + count + " assertions; two persisted crash windows; fake remote only");
    }

    static int run() throws Exception {
        assertions = 0;
        List<Throwable> failures = new ArrayList<>();
        for (boolean doneWritten : new boolean[] { false, true }) {
            String window = doneWritten ? "DONE-before-older-SUPERSEDED" : "baseline-before-DONE";
            try { interruptedReconciliation(doneWritten); System.out.println("PASS stale queue window: " + window); }
            catch (Throwable failure) { System.out.println("FAIL stale queue window: " + window + ": " + failure); failures.add(failure); }
        }
        try { sourceRedeliveryAndFence(); System.out.println("PASS stale source redelivery and offline/restore fences"); }
        catch (Throwable failure) { System.out.println("FAIL stable source regression: " + failure); failures.add(failure); }
        try { interruptedSourceUploadReusesOriginalJob(); System.out.println("PASS interrupted stable source resumes the original immutable job"); }
        catch (Throwable failure) { System.out.println("FAIL interrupted stable source regression: " + failure); failures.add(failure); }
        try { legacyPendingRequiresFreshComparison(); System.out.println("PASS legacy pending state fails closed"); }
        catch (Throwable failure) { System.out.println("FAIL legacy pending regression: " + failure); failures.add(failure); }
        if (!failures.isEmpty()) {
            AssertionError combined = new AssertionError(failures.size() + " stale queue crash-window regressions failed");
            for (Throwable failure : failures) combined.addSuppressed(failure);
            throw combined;
        }
        return assertions;
    }

    private static void interruptedSourceUploadReusesOriginalJob() throws Exception {
        File root = Files.createTempDirectory("cinderbox-source-retry-").toFile();
        try {
            File state = new File(root, "state"), saves = new File(root, "SavesCloud"), event = new File(root, "event");
            File live = new File(saves, FARM); CloudSyncCore core = new CloudSyncCore(state, saves, ACCOUNT, "desktop"); FakeRemote remote = new FakeRemote();
            farm(live, "baseline"); core.syncFarm(FARM, ConflictPolicy.ABORT, remote);
            farm(event, "new-main"); Files.write(new File(event, "SaveGameInfo").toPath(), "<Farmer><name>new-info</name></Farmer>".getBytes(StandardCharsets.UTF_8));
            remote.failAfterUpload = true; boolean failed = false;
            try { core.syncSnapshot(FARM, event, "interrupted-source", 1, ConflictPolicy.ABORT, remote); } catch (IOException expected) { failed = true; }
            check(failed, "stable-source failure after first remote commit is surfaced");
            String originalJob = core.pendingJobIds(FARM).get(0); int writes = remote.uploads;
            Result retried = new CloudSyncCore(state, saves, ACCOUNT, "desktop").syncSnapshot(FARM, event, "interrupted-source", 1, ConflictPolicy.ABORT, remote);
            equal(retried.transactionId, originalJob, "partial source redelivery retains original job identity");
            equal(retried.status, Result.Status.UPLOADED, "original source resumes allowed baseline/intended hashes");
            equal(remote.uploads, writes + 1, "resume writes only the remaining main file");
            equal(text(remote.data.get(path(FARM))), "new-main", "resumed main bytes are correct");
            equal(new String(remote.data.get(path("SaveGameInfo")), StandardCharsets.UTF_8), "<Farmer><name>new-info</name></Farmer>", "committed first file is retained exactly");
            equal(text(Files.readAllBytes(new File(live, FARM).toPath())), "baseline", "partial source retry never replaces live files");
            equal(core.pendingJobIds(FARM).size(), 0, "completed source leaves no retryable job");
        } finally { remove(root); }
    }

    private static void sourceRedeliveryAndFence() throws Exception {
        File root = Files.createTempDirectory("cinderbox-source-fence-").toFile();
        try {
            File state = new File(root, "state"), saves = new File(root, "SavesCloud"), live = new File(saves, FARM);
            File event1 = new File(root, "event-1"), event2 = new File(root, "event-2"), late = new File(root, "late-event");
            CloudSyncCore core = new CloudSyncCore(state, saves, ACCOUNT, "desktop"); FakeRemote remote = new FakeRemote();
            farm(live, "baseline"); core.syncFarm(FARM, ConflictPolicy.ABORT, remote);
            String initialBackup = core.listBackups(FARM).get(0);
            farm(event1, "old-source"); remote.failBeforeUpload = true;
            boolean failed = false;
            try { core.syncSnapshot(FARM, event1, "source-1", 1, ConflictPolicy.ABORT, remote); } catch (IOException expected) { failed = true; }
            check(failed, "stable-source upload interruption persisted");
            String oldId = core.pendingJobIds(FARM).get(0);
            farm(event2, "new-source");
            Result newer = core.syncSnapshot(FARM, event2, "source-2", 2, ConflictPolicy.ABORT, remote);
            equal(newer.status, Result.Status.UPLOADED, "newer source reconciles");
            int writes = remote.uploads, lists = remote.lists;
            Result oldRedelivery = core.syncSnapshot(FARM, event1, "source-1", 1, ConflictPolicy.ABORT, remote);
            equal(oldRedelivery.transactionId, oldId, "stable source redelivery reuses the original core job");
            equal(oldRedelivery.status, Result.Status.NO_CHANGES, "old SQLite-style redelivery is obsolete");
            equal(remote.uploads, writes, "stable old redelivery writes nothing"); equal(remote.lists, lists, "stable old redelivery never reaches remote list");
            Result duplicateSuccess = core.syncSnapshot(FARM, event2, "source-2", 2, ConflictPolicy.ABORT, remote);
            equal(duplicateSuccess.transactionId, newer.transactionId, "successful source redelivery is idempotent after host DONE loss");
            equal(remote.uploads, writes, "duplicate success never uploads again"); equal(remote.lists, lists, "duplicate success performs no network access");
            farm(event1, "mutated-source"); failed = false;
            try { core.syncSnapshot(FARM, event1, "source-1", 1, ConflictPolicy.ABORT, remote); } catch (IOException expected) { failed = true; }
            check(failed, "stable source content mutation is rejected"); equal(remote.lists, lists, "source mutation cannot reach the network");

            farm(live, "offline-newer");
            equal(core.syncFarm(FARM, ConflictPolicy.ABORT, remote, 10).status, Result.Status.UPLOADED, "offline comparison commits observed source fence");
            farm(late, "never-attempted-old-source"); writes = remote.uploads; lists = remote.lists;
            equal(core.syncSnapshot(FARM, late, "late-source", 8, ConflictPolicy.ABORT, remote).status, Result.Status.NO_CHANGES, "previously unattempted old source is fenced before repackaging can upload");
            equal(remote.uploads, writes, "offline fence blocks stale source writes"); equal(remote.lists, lists, "offline fence blocks stale source network access");
            equal(core.restoreBackup(FARM, initialBackup, 20).status, Result.Status.DOWNLOADED, "restore accepts current delivery fence");
            File scope = new File(new File(new File(state, ACCOUNT), "desktop"), FARM);
            Properties restored = load(new File(scope, "baseline.properties"));
            equal(restored.getProperty("schema"), "0", "restore invalidates content baseline");
            equal(restored.getProperty("sourceFence"), "20", "restore retains delivery fence in the same durable record");
            equal(core.syncSnapshot(FARM, late, "older-after-restore", 19, ConflictPolicy.ABORT, remote).status, Result.Status.NO_CHANGES, "baseline invalidation cannot resurrect pre-restore source");
            equal(remote.uploads, writes, "restore fence prevents old cloud overwrite"); equal(remote.lists, lists, "restore fence blocks network access");
        } finally { remove(root); }
    }

    private static void legacyPendingRequiresFreshComparison() throws Exception {
        File root = Files.createTempDirectory("cinderbox-legacy-pending-").toFile();
        try {
            File state = new File(root, "state"), saves = new File(root, "SavesCloud"), event = new File(root, "event");
            CloudSyncCore core = new CloudSyncCore(state, saves, ACCOUNT, "desktop"); FakeRemote remote = new FakeRemote();
            farm(new File(saves, FARM), "baseline"); core.syncFarm(FARM, ConflictPolicy.ABORT, remote);
            farm(event, "legacy-old"); remote.failBeforeUpload = true;
            try { core.syncSnapshot(FARM, event, ConflictPolicy.ABORT, remote); } catch (IOException expected) { }
            File scope = new File(new File(new File(state, ACCOUNT), "desktop"), FARM);
            File baselineFile = new File(scope, "baseline.properties"); Properties baseline = load(baselineFile);
            baseline.remove("reconciledJobId"); baseline.remove("sourceFence"); store(baselineFile, baseline);
            File queued = new File(new File(scope, "queue"), core.pendingJobIds(FARM).get(0) + ".properties"); Properties job = load(queued);
            job.remove("reconciliationAware"); job.remove("sourceSequence"); job.remove("sourceFence"); store(queued, job);
            int writes = remote.uploads, lists = remote.lists;
            equal(core.retryPending(FARM, ConflictPolicy.ABORT, remote).status, Result.Status.CONFLICT, "legacy retry needs a new comparison");
            equal(core.retryPending(FARM, ConflictPolicy.LOCAL_WINS, remote).status, Result.Status.CONFLICT, "legacy retry cannot promote itself through policy");
            equal(remote.uploads, writes, "legacy queue writes no cloud bytes"); equal(remote.lists, lists, "legacy queue performs no network access");
            equal(load(queued).getProperty("reconciliationAware"), "false", "legacy conflict persistence does not upgrade its provenance");
            equal(core.syncFarm(FARM, ConflictPolicy.ABORT, remote).status, Result.Status.NO_CHANGES, "fresh offline live comparison migrates old baseline safely");
            equal(core.pendingJobIds(FARM).size(), 0, "fresh comparison retires legacy pending snapshot");
        } finally { remove(root); }
    }

    private static void interruptedReconciliation(boolean doneWritten) throws Exception {
        File root = Files.createTempDirectory("cinderbox-stale-pending-").toFile();
        try {
            File state = new File(root, "state"), saves = new File(root, "SavesCloud");
            File live = new File(saves, FARM), oldEvent = new File(root, "old-event"), newEvent = new File(root, "new-event");
            CloudSyncCore core = new CloudSyncCore(state, saves, ACCOUNT, "desktop");
            FakeRemote remote = new FakeRemote();
            farm(live, "baseline");
            equal(core.syncFarm(FARM, ConflictPolicy.ABORT, remote).status, Result.Status.UPLOADED, "initial baseline created");
            farm(live, "live-game-has-advanced");
            farm(oldEvent, "older-event");
            remote.failBeforeUpload = true;
            boolean failed = false;
            try { core.syncSnapshot(FARM, oldEvent, ConflictPolicy.ABORT, remote); }
            catch (IOException expected) { failed = true; }
            check(failed, "old upload failed before commit");
            List<String> pending = core.pendingJobIds(FARM);
            equal(pending.size(), 1, "one old durable job remains");
            String oldId = pending.get(0);
            File scope = new File(new File(new File(state, ACCOUNT), "desktop"), FARM);
            File oldQueue = new File(new File(scope, "queue"), oldId + ".properties");
            byte[] oldQueueBeforeSupersession = Files.readAllBytes(oldQueue.toPath());
            equal(load(oldQueue).getProperty("operation"), "UPLOAD", "old retry is an interrupted upload");
            farm(newEvent, "newer-event");
            Result newer = core.syncSnapshot(FARM, newEvent, ConflictPolicy.ABORT, remote);
            equal(newer.status, Result.Status.UPLOADED, "newer snapshot reconciled");
            check(oldId.compareTo(newer.transactionId) < 0, "durable job IDs are ordered");

            // Keep the actual newly published baseline. Restore only writes that could not
            // have happened yet at the selected boundary: the old supersession, and (in
            // the first case) the newer DONE status. This is a persisted-state crash
            // simulation, not an actual process kill or real Steam transfer.
            Files.write(oldQueue.toPath(), oldQueueBeforeSupersession);
            File newQueue = new File(new File(scope, "queue"), newer.transactionId + ".properties");
            if (!doneWritten) { Properties p = load(newQueue); p.setProperty("status", "IN_PROGRESS"); store(newQueue, p); }
            equal(load(newQueue).getProperty("status"), doneWritten ? "DONE" : "IN_PROGRESS", "selected crash boundary persisted");
            int writesBeforeRetry = remote.uploads;
            CloudSyncCore reopened = new CloudSyncCore(state, saves, ACCOUNT, "desktop");
            Result retried = reopened.retryPending(FARM, ConflictPolicy.ABORT, remote);
            equal(remote.uploads, writesBeforeRetry, "old queued snapshot must perform zero cloud writes after newer baseline");
            equal(text(remote.data.get(path(FARM))), "newer-event", "new cloud content must not regress");
            equal(retried.status, Result.Status.NO_CHANGES, "stale retry reports no changes");
            equal(load(oldQueue).getProperty("status"), "SUPERSEDED", "stale queue entry is persistently retired");
            equal(text(Files.readAllBytes(new File(live, FARM).toPath())), "live-game-has-advanced", "online retry never changes live saves");
            if (!doneWritten) {
                equal(reopened.retryPending(FARM, ConflictPolicy.ABORT, remote).status, Result.Status.NO_CHANGES, "same newer job can finish after baseline publication");
                equal(remote.uploads, writesBeforeRetry, "finishing the newer job adds no cloud writes");
            }
            equal(reopened.pendingJobIds(FARM).size(), 0, "no obsolete upload remains retryable");
        } finally { remove(root); }
    }

    private static final class FakeRemote implements RemoteStore {
        final SortedMap<String, byte[]> data = new TreeMap<>();
        int uploads, lists;
        boolean failBeforeUpload, failAfterUpload;
        public Map<String, RemoteFile> list() {
            lists++;
            Map<String, RemoteFile> result = new TreeMap<>();
            for (Map.Entry<String, byte[]> item : data.entrySet()) result.put(item.getKey(), new RemoteFile(item.getKey(), CloudSyncCore.sha1(item.getValue()), item.getValue().length, 0));
            return result;
        }
        public byte[] download(String path) throws IOException { byte[] value = data.get(path); if (value == null) throw new IOException("missing fake file"); return value.clone(); }
        public void upload(String path, byte[] bytes) throws IOException {
            if (failBeforeUpload) { failBeforeUpload = false; throw new IOException("injected failure before upload commit"); }
            uploads++; data.put(path, bytes.clone());
            if (failAfterUpload) { failAfterUpload = false; throw new IOException("injected failure after upload commit"); }
        }
    }

    private static void farm(File directory, String version) throws IOException {
        Files.createDirectories(directory.toPath());
        Files.write(new File(directory, FARM).toPath(), ("<SaveGame><testVersion>" + version + "</testVersion></SaveGame>").getBytes(StandardCharsets.UTF_8));
        Files.write(new File(directory, "SaveGameInfo").toPath(), "<Farmer/>".getBytes(StandardCharsets.UTF_8));
    }
    private static String path(String name) { return CloudSyncCore.NEW_FARM_PREFIX + FARM + "/" + name; }
    private static String text(byte[] bytes) { return new String(bytes, StandardCharsets.UTF_8).replace("<SaveGame><testVersion>", "").replace("</testVersion></SaveGame>", ""); }
    private static Properties load(File file) throws IOException { Properties p = new Properties(); try (InputStream input = new FileInputStream(file)) { p.load(input); } return p; }
    private static void store(File file, Properties p) throws IOException { try (OutputStream output = new FileOutputStream(file)) { p.store(output, "simulated interrupted reconciliation boundary"); } }
    private static void equal(Object actual, Object expected, String message) { check(Objects.equals(actual, expected), message + " (actual=" + actual + ", expected=" + expected + ")"); }
    private static void check(boolean value, String message) { assertions++; if (!value) throw new AssertionError(message); }
    private static void remove(File file) throws IOException { if (!file.exists()) return; if (file.isDirectory()) { File[] files = file.listFiles(); if (files != null) for (File child : files) remove(child); } Files.delete(file.toPath()); }
}
