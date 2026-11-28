package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.channels.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.util.*;

/**
 * Blocking, account/platform/farm-isolated sync engine. No Android or network dependencies.
 * syncFarm/recover must finish successfully before the caller permits the game to run.
 * syncSnapshot is upload-only: its supplied directory must contain an already completed
 * immutable Saved-event snapshot, never the live save directory. It never writes live saves.
 * Download commits stage on the live directory's filesystem, then use atomic directory
 * renames and a durable private rollback journal. Unsupported atomic rename blocks the
 * transaction; the engine never falls back to copying over the live directory.
 */
public final class CloudSyncCore {
    public static final String NEW_FARM_PREFIX = "%WinAppDataRoaming%StardewValley/Saves/";
    private static final long MAX_FILE = 64L * 1024 * 1024;
    private final File stateRoot, savesRoot;
    private final String steamId, platform;

    public CloudSyncCore(File stateRoot, File savesRoot, String steamId, String platform) {
        if (stateRoot == null || savesRoot == null || steamId == null || !steamId.matches("[1-9][0-9]{0,19}") || !("desktop".equals(platform) || "mobile".equals(platform)))
            throw new IllegalArgumentException("Expected state root, saves root, numeric SteamID and desktop/mobile platform");
        this.stateRoot = canonical(stateRoot);
        this.savesRoot = canonical(savesRoot);
        if (contains(this.stateRoot, this.savesRoot) || contains(this.savesRoot, this.stateRoot))
            throw new IllegalArgumentException("State and saves roots must be separate, non-overlapping directories");
        this.steamId = steamId;
        this.platform = platform;
    }

    public Result syncFarm(String farm, ConflictPolicy policy, RemoteStore remote) throws Exception {
        return syncFarm(farm, policy, remote, 0);
    }

    /** sourceFence is the highest durable host delivery sequence observed before this offline comparison. */
    public Result syncFarm(String farm, ConflictPolicy policy, RemoteStore remote, long sourceFence) throws Exception {
        validateFarm(farm);
        validateSourceFence(sourceFence);
        try (FarmLock lock = lock(farm)) {
            recoverFarm(lock.directory, farm);
            Snapshot snapshot = readSnapshot(farmDirectory(farm), farm, false);
            return execute(lock.directory, farm, createJob(lock.directory, snapshot, false, null, 0, sourceFence), policy, remote);
        }
    }

    public Result syncSnapshot(String farm, File immutableSnapshot, ConflictPolicy policy, RemoteStore remote) throws Exception {
        return syncSnapshot(farm, immutableSnapshot, null, 0, policy, remote);
    }

    /** Stable host identity and monotonic sequence must survive redelivery; neither may be regenerated on retry. */
    public Result syncSnapshot(String farm, File immutableSnapshot, String sourceId, long sourceSequence, ConflictPolicy policy, RemoteStore remote) throws Exception {
        validateFarm(farm);
        if (sourceId != null && (sourceId.isEmpty() || sourceId.length() > 512 || sourceSequence <= 0)) throw new IllegalArgumentException("Stable source identity requires a positive delivery sequence");
        if (sourceId == null && sourceSequence != 0) throw new IllegalArgumentException("Source sequence requires a stable identity");
        if (immutableSnapshot == null || canonical(immutableSnapshot).equals(farmDirectory(farm)))
            throw new IllegalArgumentException("Saved-event upload requires an external immutable snapshot, not live saves");
        try (FarmLock lock = lock(farm)) {
            // Recovering an interrupted download writes live saves; online upload must not do so.
            if (needsRecovery(lock.directory)) throw new IOException("Download recovery required before online snapshot upload");
            Snapshot snapshot = readSnapshot(canonical(immutableSnapshot), farm, true);
            Job job;
            if (sourceId == null) job = createJob(lock.directory, snapshot, true);
            else {
                File mappingFile = new File(mkdir(new File(lock.directory, "sources")), digest(sourceId.getBytes(StandardCharsets.UTF_8)) + ".properties");
                Properties mapping = load(mappingFile);
                if (mappingFile.exists()) {
                    if (!sourceId.equals(mapping.getProperty("sourceId")) || sourceSequence != nonnegativeLong(mapping, "sourceSequence")) throw new IOException("Stable source identity/sequence changed");
                    job = readJob(lock.directory, mapping.getProperty("jobId", ""));
                    if (!sourceId.equals(job.sourceId) || sourceSequence != job.sourceSequence || !snapshot.fingerprint().equals(job.fingerprint)) throw new IOException("Stable source snapshot was modified");
                } else {
                    job = createJob(lock.directory, snapshot, true, sourceId, sourceSequence, sourceSequence);
                    mapping.setProperty("sourceId", sourceId); mapping.setProperty("sourceSequence", Long.toString(sourceSequence)); mapping.setProperty("jobId", job.id);
                    atomicProperties(mappingFile, mapping); // Must precede all network access for this source.
                }
            }
            return execute(lock.directory, farm, job, policy, remote);
        }
    }

    /** Local standard farms only. The caller may merge names from RemoteStore.list(). */
    public List<String> listFarmNames() throws IOException {
        List<String> names = new ArrayList<>();
        if (!savesRoot.exists()) return names;
        for (File child : children(savesRoot)) {
            if (isFarm(child.getName()) && child.isDirectory() && !Files.isSymbolicLink(child.toPath()) &&
                new File(child, child.getName()).isFile() && new File(child, "SaveGameInfo").isFile()) names.add(child.getName());
        }
        Collections.sort(names);
        return Collections.unmodifiableList(names);
    }

    /** Must run while the game is stopped. Any recovery exception is a launch-blocking error. */
    public int recover() throws IOException {
        File scope = scopeDirectory();
        int recovered = 0;
        for (File farm : children(scope)) {
            if (!isFarm(farm.getName()) || !farm.isDirectory()) continue;
            try (FarmLock lock = lock(farm.getName())) {
                if (recoverFarm(lock.directory, farm.getName())) recovered++;
            }
        }
        return recovered;
    }

    public List<String> pendingJobIds(String farm) throws IOException {
        validateFarm(farm);
        try (FarmLock lock = lock(farm)) { return pending(lock.directory); }
    }

    /** Validated, completed local backup IDs in this account/platform/farm scope, newest first. */
    public List<String> listBackups(String farm) throws IOException {
        validateFarm(farm);
        try (FarmLock lock = lock(farm)) {
            List<String> ids = new ArrayList<>();
            for (File backup : children(mkdir(new File(lock.directory, "backups")))) {
                rejectLink(backup);
                if (!backup.isDirectory() || !backup.getName().matches("[0-9A-Za-z-]+")) continue;
                Properties p = load(new File(backup, "backup-ready.properties"));
                if ("true".equals(p.getProperty("ready")) && steamId.equals(p.getProperty("steamId")) && platform.equals(p.getProperty("platform")) && farm.equals(p.getProperty("farm"))) ids.add(backup.getName());
            }
            ids.sort(Collections.reverseOrder()); return Collections.unmodifiableList(ids);
        }
    }

    /** Offline only. Restores standard files, preserving unrelated files; never writes cloud. */
    public Result restoreBackup(String farm, String backupId) throws IOException {
        return restoreBackup(farm, backupId, 0);
    }

    public Result restoreBackup(String farm, String backupId, long sourceFence) throws IOException {
        validateFarm(farm);
        validateSourceFence(sourceFence);
        if (backupId == null || !backupId.matches("[0-9A-Za-z-]+")) throw new IllegalArgumentException("Invalid backup ID");
        try (FarmLock lock = lock(farm)) {
            recoverFarm(lock.directory, farm);
            File chosen = child(mkdir(new File(lock.directory, "backups")), backupId);
            Properties marker = load(new File(chosen, "backup-ready.properties"));
            if (!"true".equals(marker.getProperty("ready")) || !steamId.equals(marker.getProperty("steamId")) || !platform.equals(marker.getProperty("platform")) || !farm.equals(marker.getProperty("farm"))) throw new IOException("Backup scope/ready marker mismatch");
            String candidateName = marker.getProperty("candidate", "");
            if (!("local-snapshot".equals(candidateName) || "local-before".equals(candidateName))) throw new IOException("Invalid backup candidate");
            File candidate = child(chosen, candidateName);
            if (!treeFingerprint(candidate).equals(marker.getProperty("treeFingerprint"))) throw new IOException("Backup integrity check failed");
            Snapshot restore = readSnapshot(candidate, farm, true);
            File live = farmDirectory(farm); Snapshot current = readSnapshot(live, farm, false);
            boolean existed = live.exists(); String currentTree = treeFingerprint(live);
            String restoreJobId = nextJobId(lock.directory);
            String id = restoreJobId + "-restore";
            File backup = newBackup(lock.directory, id), previous = new File(backup, "local-before"), stage = new File(backup, "replacement");
            if (existed) { copyTree(live, previous); copyTree(previous, stage); } else mkdir(stage);
            if (!currentTree.equals(treeFingerprint(previous)) || !currentTree.equals(treeFingerprint(live))) throw new IOException("Current directory changed during restore preparation");
            requireLiveUnchanged(farm, current);
            for (String name : standardNames(farm)) Files.deleteIfExists(new File(stage, name).toPath());
            writeSnapshot(stage, restore);
            if (!readSnapshot(stage, farm, true).hashes().equals(restore.hashes())) throw new IOException("Backup staging failed");
            if (!current.files.isEmpty()) markBackupReady(backup, "local-before", farm);
            if (!currentTree.equals(treeFingerprint(live))) throw new IOException("Current directory changed before restore commit");
            for (String pendingId : pending(lock.directory))
                finish(lock.directory, readJob(lock.directory, pendingId), "SUPERSEDED", "Explicit local restore requested; stale snapshots require a new comparison");
            commitDirectory(lock.directory, farm, backup, stage, existed, restore, null, restoreJobId, sourceFence);
            return result(Result.Status.DOWNLOADED, "Restored backup; previous local files backed up and sync baseline invalidated", restore.files.size(), id);
        }
    }

    /** Reuses the durable original snapshot; it never recaptures current live save bytes. */
    public Result retryPending(String farm, ConflictPolicy policy, RemoteStore remote) throws Exception {
        validateFarm(farm);
        try (FarmLock lock = lock(farm)) {
            List<String> jobs = pending(lock.directory);
            if (jobs.isEmpty()) return result(Result.Status.NO_CHANGES, "No pending jobs", 0, "");
            Job job = readJob(lock.directory, jobs.get(0));
            if (job.uploadOnly && needsRecovery(lock.directory)) throw new IOException("Offline download recovery required");
            if (!job.uploadOnly) recoverFarm(lock.directory, farm);
            return execute(lock.directory, farm, job, policy, remote);
        }
    }

    private Result execute(File state, String farm, Job job, ConflictPolicy policy, RemoteStore remote) throws Exception {
        Objects.requireNonNull(policy, "policy"); Objects.requireNonNull(remote, "remote");
        try {
            Properties baseline = readBaseline(state, farm);
            if (!job.reconciliationAware) return conflict(state, job, "Legacy queued snapshot requires a fresh offline comparison; no automatic retry is safe");
            String reconciledJob = baseline.getProperty("reconciledJobId", "");
            if ((!reconciledJob.isEmpty() && job.id.compareTo(reconciledJob) < 0) ||
                (job.sourceId != null && job.sourceSequence <= nonnegativeLong(baseline, "sourceFence"))) {
                finish(state, job, "SUPERSEDED", "A newer durable reconciliation already covers this job or source delivery");
                return result(Result.Status.NO_CHANGES, "Stale snapshot retired before network access", 0, job.id);
            }
            Snapshot local = readSnapshot(job.snapshot, farm, false);
            if (!local.fingerprint().equals(job.fingerprint)) throw new IOException("Durable immutable snapshot was modified");
            RemoteView cloud = remoteView(remote, farm);
            boolean known = "1".equals(baseline.getProperty("schema"));
            boolean resumeUpload = "UPLOAD".equals(job.operation) && resumableUpload(local, cloud, baseline);
            if (!cloud.files.isEmpty() && !(cloud.byName.containsKey(farm) && cloud.byName.containsKey("SaveGameInfo")) && !resumeUpload) throw new IOException("Remote farm is missing its main file or SaveGameInfo");
            if (cloud.ambiguous && !resumeUpload) return conflict(state, job, "Different cloud versions share one standard filename; resolve duplicate paths explicitly");
            boolean same = local.hashes().equals(cloud.hashes());
            if (same) {
                saveBaseline(state, farm, local, cloud, job.id, job.sourceFence);
                finish(state, job, "DONE", "Already identical");
                return result(Result.Status.NO_CHANGES, "Local snapshot and cloud are identical", 0, job.id);
            }
            boolean localChanged = !known || !local.fingerprint().equals(baseline.getProperty("localFingerprint"));
            boolean remoteChanged = !known || !cloud.fingerprint().equals(baseline.getProperty("remoteFingerprint"));
            boolean upload;
            if (resumeUpload) upload = true;
            else if (known && !localChanged && !remoteChanged) {
                saveBaseline(state, farm, local, cloud, job.id, job.sourceFence);
                finish(state, job, "DONE", "No changes since durable baseline");
                return result(Result.Status.NO_CHANGES, "No changes since durable baseline", 0, job.id);
            } else if (known && localChanged && !remoteChanged) upload = true;
            else if (known && !localChanged && remoteChanged) upload = false;
            else if (!known && cloud.files.isEmpty() && !local.files.isEmpty()) upload = true;
            else if (!known && local.files.isEmpty() && !cloud.files.isEmpty()) upload = false;
            else if (policy == ConflictPolicy.ABORT) return conflict(state, job, "Both sides changed, or no common baseline exists");
            else upload = policy == ConflictPolicy.LOCAL_WINS;
            if (upload && local.files.isEmpty()) return conflict(state, job, "Local deletion is not propagated to Steam Cloud");
            if (!upload && cloud.files.isEmpty()) return conflict(state, job, "Cloud deletion is not propagated to live saves");
            if (!upload && job.uploadOnly) return conflict(state, job, "Cloud restore requires offline syncFarm; Saved-event uploads never write live saves");
            job.operation = upload ? "UPLOAD" : "DOWNLOAD";
            finish(state, job, "IN_PROGRESS", upload ? "Uploading immutable snapshot" : "Downloading checked cloud snapshot");
            Result answer = upload ? upload(state, farm, job, local, cloud, remote) : download(state, farm, job, local, cloud, remote);
            finish(state, job, "DONE", answer.message);
            return answer;
        } catch (Exception error) {
            try { finish(state, job, "FAILED", error.getClass().getSimpleName() + ": " + error.getMessage()); }
            catch (Exception persistenceError) { error.addSuppressed(persistenceError); }
            throw error;
        }
    }

    private Result upload(File state, String farm, Job job, Snapshot local, RemoteView before, RemoteStore remote) throws Exception {
        if (!job.uploadOnly) requireLiveUnchanged(farm, local);
        File backup = newBackup(state, job.id);
        writeSnapshot(new File(backup, "local-snapshot"), local);
        backupRemote(new File(backup, "cloud-before"), before, remote);
        assertRemote(before, remoteView(remote, farm), "Cloud changed while preparing backup");
        if (!job.uploadOnly) requireLiveUnchanged(farm, local);
        markBackupReady(backup, "local-snapshot", farm);
        RemoteView expected = before;
        int changes = 0;
        for (Map.Entry<String, byte[]> file : local.files.entrySet()) {
            List<RemoteFile> destinations = expected.byName.get(file.getKey());
            if (destinations == null) destinations = Collections.singletonList(new RemoteFile(newPath(before, farm, file.getKey()), digest(file.getValue()), file.getValue().length, 0));
            for (RemoteFile destination : destinations) {
                String hash = digest(file.getValue());
                RemoteFile old = expected.files.get(destination.path);
                if (old != null && hash.equals(old.sha1) && old.size == file.getValue().length) continue;
                assertRemote(expected, remoteView(remote, farm), "Cloud changed immediately before upload");
                if (!job.uploadOnly) requireLiveUnchanged(farm, local);
                // Network receives a private clone; a provider cannot mutate the durable source.
                remote.upload(destination.path, file.getValue().clone());
                Map<String, RemoteFile> nextFiles = new TreeMap<>(expected.files);
                nextFiles.put(destination.path, new RemoteFile(destination.path, hash, file.getValue().length, 0));
                RemoteView next = new RemoteView(nextFiles, farm);
                assertRemote(next, remoteView(remote, farm), "Cloud changed or uploaded bytes were not committed");
                byte[] readBack = checkedDownload(remote, nextFiles.get(destination.path));
                writeBytes(new File(mkdir(new File(backup, "cloud-after")), digest(destination.path.getBytes(StandardCharsets.UTF_8))), readBack);
                assertRemote(next, remoteView(remote, farm), "Cloud changed after upload verification");
                expected = next; changes++;
            }
        }
        backupRemote(new File(backup, "cloud-after-complete"), expected, remote);
        assertRemote(expected, remoteView(remote, farm), "Cloud changed during final backup");
        if (!job.uploadOnly) requireLiveUnchanged(farm, local);
        saveBaseline(state, farm, local, expected, job.id, job.sourceFence);
        return result(Result.Status.UPLOADED, "Uploaded immutable snapshot; cloud before/after backups verified", changes, job.id);
    }

    private Result download(File state, String farm, Job job, Snapshot local, RemoteView cloud, RemoteStore remote) throws Exception {
        File backup = newBackup(state, job.id);
        File live = farmDirectory(farm), previous = new File(backup, "local-before"), stage = new File(backup, "replacement");
        boolean existed = live.exists();
        if (existed) { copyTree(live, previous); copyTree(previous, stage); } else mkdir(stage);
        String beforeTree = treeFingerprint(live);
        if (!beforeTree.equals(treeFingerprint(previous))) throw new IOException("Local tree changed while creating restore backup");
        requireLiveUnchanged(farm, local);
        for (String name : standardNames(farm)) Files.deleteIfExists(new File(stage, name).toPath());
        for (Map.Entry<String, List<RemoteFile>> item : cloud.byName.entrySet()) {
            RemoteFile source = item.getValue().get(0);
            writeBytes(new File(stage, item.getKey()), checkedDownload(remote, source));
        }
        Snapshot replacement = readSnapshot(stage, farm, true);
        if (!replacement.hashes().equals(cloud.hashes())) throw new IOException("Staged cloud snapshot differs from checked metadata");
        assertRemote(cloud, remoteView(remote, farm), "Cloud changed while downloading");
        if (!beforeTree.equals(treeFingerprint(live))) throw new IOException("Local directory changed before restore commit");
        if (!local.files.isEmpty()) markBackupReady(backup, "local-before", farm);
        commitDirectory(state, farm, backup, stage, existed, replacement, cloud, job.id, job.sourceFence);
        return result(Result.Status.DOWNLOADED, "Restored checked directory transaction; previous directory retained in isolated backup", replacement.files.size(), job.id);
    }

    private void commitDirectory(File state, String farm, File backup, File stage, boolean existed, Snapshot replacement, RemoteView cloud, String reconciledJobId, long sourceFence) throws IOException {
        File live = farmDirectory(farm);
        File baseline = new File(state, "baseline.properties");
        if (baseline.exists()) copyFile(baseline, new File(backup, "baseline-before.properties"));
        Properties journal = new Properties();
        journal.setProperty("state", "APPLYING"); journal.setProperty("backup", backup.getName());
        journal.setProperty("farm", farm); journal.setProperty("existed", Boolean.toString(existed));
        journal.setProperty("baselineExisted", Boolean.toString(baseline.exists()));
        journal.setProperty("swapId", UUID.randomUUID().toString());
        atomicProperties(new File(state, "download-transaction.properties"), journal);
        try {
            replaceTree(live, stage, journal.getProperty("swapId"));
            if (!treeFingerprint(live).equals(treeFingerprint(stage))) throw new IOException("Restored directory failed complete verification");
            if (cloud == null) invalidateBaseline(state, farm, reconciledJobId, sourceFence);
            else saveBaseline(state, farm, replacement, cloud, reconciledJobId, sourceFence);
            journal.setProperty("state", "DONE");
            atomicProperties(new File(state, "download-transaction.properties"), journal);
        } catch (Exception failure) {
            try { recoverFarm(state, farm); } catch (Exception recoveryFailure) { failure.addSuppressed(recoveryFailure); }
            throw failure;
        }
    }

    private void markBackupReady(File backup, String candidate, String farm) throws IOException {
        File directory = child(backup, candidate); readSnapshot(directory, farm, true);
        Properties marker = new Properties(); marker.setProperty("ready", "true"); marker.setProperty("steamId", steamId); marker.setProperty("platform", platform); marker.setProperty("farm", farm); marker.setProperty("candidate", candidate); marker.setProperty("treeFingerprint", treeFingerprint(directory));
        atomicProperties(new File(backup, "backup-ready.properties"), marker);
    }

    private boolean recoverFarm(File state, String farm) throws IOException {
        File journalFile = new File(state, "download-transaction.properties");
        Properties journal = load(journalFile);
        if (!"APPLYING".equals(journal.getProperty("state"))) return false;
        if (!farm.equals(journal.getProperty("farm"))) throw new IOException("Recovery farm identity mismatch");
        String backupName = journal.getProperty("backup", "");
        if (!backupName.matches("[0-9A-Za-z-]+")) throw new IOException("Invalid recovery backup identifier");
        File backup = child(mkdir(new File(state, "backups")), backupName);
        File live = farmDirectory(farm), previous = new File(backup, "local-before");
        String recoveryId = journal.getProperty("recoverySwapId");
        if (recoveryId == null) {
            recoveryId = UUID.randomUUID().toString();
            journal.setProperty("recoverySwapId", recoveryId);
            atomicProperties(journalFile, journal);
        }
        if (Boolean.parseBoolean(journal.getProperty("existed"))) {
            if (!previous.isDirectory()) throw new IOException("Required rollback directory is missing; block game launch");
            replaceTree(live, previous, recoveryId);
            if (!treeFingerprint(live).equals(treeFingerprint(previous))) throw new IOException("Rollback directory verification failed; block game launch");
        } else deleteTree(live);
        cleanupSwap(live, journal.getProperty("swapId"));
        cleanupSwap(live, recoveryId);
        File baseline = new File(state, "baseline.properties");
        if (Boolean.parseBoolean(journal.getProperty("baselineExisted"))) {
            File previousBaseline = new File(backup, "baseline-before.properties");
            if (!previousBaseline.isFile()) throw new IOException("Required rollback baseline missing");
            copyFile(previousBaseline, baseline);
        } else Files.deleteIfExists(baseline.toPath());
        journal.setProperty("state", "ROLLED_BACK");
        atomicProperties(journalFile, journal);
        return true;
    }

    private static boolean needsRecovery(File state) throws IOException { return "APPLYING".equals(load(new File(state, "download-transaction.properties")).getProperty("state")); }

    private Properties readBaseline(File state, String farm) throws IOException {
        Properties p = load(new File(state, "baseline.properties"));
        if (!p.isEmpty() && (!("1".equals(p.getProperty("schema")) || "0".equals(p.getProperty("schema"))) ||
            !steamId.equals(p.getProperty("steamId")) || !platform.equals(p.getProperty("platform")) || !farm.equals(p.getProperty("farm")))) throw new IOException("Baseline scope/schema mismatch");
        String jobId = p.getProperty("reconciledJobId", "");
        if (!jobId.isEmpty() && !jobId.matches("[0-9]{19}-[0-9a-fA-F-]{36}")) throw new IOException("Invalid reconciliation job identifier");
        nonnegativeLong(p, "sourceFence");
        return p;
    }

    private void saveBaseline(File state, String farm, Snapshot local, RemoteView remote, String jobId, long sourceFence) throws IOException {
        Properties p = new Properties(); p.setProperty("schema", "1"); p.setProperty("steamId", steamId); p.setProperty("platform", platform); p.setProperty("farm", farm);
        p.setProperty("localFingerprint", local.fingerprint()); p.setProperty("remoteFingerprint", remote.fingerprint());
        for (Map.Entry<String, String> e : local.hashes().entrySet()) p.setProperty("local." + e.getKey(), e.getValue());
        for (Map.Entry<String, String> e : remote.hashes().entrySet()) p.setProperty("remote." + e.getKey(), e.getValue());
        p.setProperty("reconciledJobId", jobId);
        p.setProperty("sourceFence", Long.toString(Math.max(sourceFence, nonnegativeLong(readBaseline(state, farm), "sourceFence"))));
        atomicProperties(new File(state, "baseline.properties"), p);
    }

    private void invalidateBaseline(File state, String farm, String jobId, long sourceFence) throws IOException {
        Properties p = new Properties(); p.setProperty("schema", "0"); p.setProperty("steamId", steamId); p.setProperty("platform", platform); p.setProperty("farm", farm);
        p.setProperty("reconciledJobId", jobId);
        p.setProperty("sourceFence", Long.toString(Math.max(sourceFence, nonnegativeLong(readBaseline(state, farm), "sourceFence"))));
        atomicProperties(new File(state, "baseline.properties"), p);
    }

    private static void validateSourceFence(long value) { if (value < 0) throw new IllegalArgumentException("Source fence must be nonnegative"); }
    private static long nonnegativeLong(Properties p, String key) throws IOException {
        try { long value = Long.parseLong(p.getProperty(key, "0")); if (value < 0) throw new NumberFormatException(); return value; }
        catch (NumberFormatException e) { throw new IOException("Invalid durable " + key, e); }
    }

    private Job createJob(File state, Snapshot snapshot, boolean uploadOnly) throws IOException {
        return createJob(state, snapshot, uploadOnly, null, 0, 0);
    }

    private Job createJob(File state, Snapshot snapshot, boolean uploadOnly, String sourceId, long sourceSequence, long sourceFence) throws IOException {
        String id = nextJobId(state);
        File directory = child(mkdir(new File(state, "snapshots")), id);
        writeSnapshot(directory, snapshot);
        Job job = new Job(id, directory, snapshot.fingerprint(), uploadOnly, sourceId, sourceSequence, sourceFence, true);
        finish(state, job, "PREPARED", "Immutable snapshot persisted before network access");
        return job;
    }

    private String nextJobId(File state) throws IOException {
        File sequenceFile = new File(state, "job-sequence.properties"); Properties sequence = load(sequenceFile);
        long previous; try { previous = Long.parseLong(sequence.getProperty("last", "0")); } catch (NumberFormatException e) { throw new IOException("Invalid durable job sequence", e); }
        if (previous == Long.MAX_VALUE) throw new IOException("Job sequence exhausted");
        long next = Math.max(System.currentTimeMillis(), previous + 1); sequence.setProperty("last", Long.toString(next)); atomicProperties(sequenceFile, sequence);
        return String.format(Locale.ROOT, "%019d", next) + "-" + UUID.randomUUID();
    }

    private static Job readJob(File state, String id) throws IOException {
        Properties p = load(new File(new File(state, "queue"), id + ".properties"));
        if (!id.equals(p.getProperty("id")) || !id.matches("[0-9A-Za-z-]+")) throw new IOException("Invalid queued job");
        String fingerprint = p.getProperty("fingerprint", "");
        if (!fingerprint.matches("[0-9a-f]{40}")) throw new IOException("Invalid queued snapshot fingerprint");
        String sourceId = p.getProperty("sourceId");
        long sourceSequence = nonnegativeLong(p, "sourceSequence"), sourceFence = nonnegativeLong(p, "sourceFence");
        if ((sourceId == null && sourceSequence != 0) || (sourceId != null && (sourceId.isEmpty() || sourceSequence == 0 || sourceFence < sourceSequence))) throw new IOException("Invalid durable source identity/sequence");
        Job job = new Job(id, child(new File(state, "snapshots"), id), fingerprint, Boolean.parseBoolean(p.getProperty("uploadOnly")), sourceId, sourceSequence, sourceFence, "true".equals(p.getProperty("reconciliationAware")));
        job.operation = p.getProperty("operation", ""); return job;
    }

    private static void finish(File state, Job job, String status, String message) throws IOException {
        Properties p = new Properties(); p.setProperty("id", job.id); p.setProperty("fingerprint", job.fingerprint); p.setProperty("uploadOnly", Boolean.toString(job.uploadOnly)); p.setProperty("operation", job.operation); p.setProperty("status", status); p.setProperty("message", message == null ? "" : message); p.setProperty("updatedAt", Long.toString(System.currentTimeMillis()));
        p.setProperty("reconciliationAware", Boolean.toString(job.reconciliationAware)); p.setProperty("sourceSequence", Long.toString(job.sourceSequence)); p.setProperty("sourceFence", Long.toString(job.sourceFence));
        if (job.sourceId != null) p.setProperty("sourceId", job.sourceId);
        atomicProperties(new File(mkdir(new File(state, "queue")), job.id + ".properties"), p);
        if ("DONE".equals(status)) {
            // A newer successfully reconciled snapshot makes older failed snapshots historical.
            // Retain their bytes for audit, but never let a later retry roll newer progress back.
            for (String older : pending(state)) if (older.compareTo(job.id) < 0) finish(state, readJob(state, older), "SUPERSEDED", "Reconciled by later job " + job.id);
        }
    }

    private static List<String> pending(File state) throws IOException {
        List<String> result = new ArrayList<>(); File queue = mkdir(new File(state, "queue"));
        for (File file : children(queue)) if (file.getName().endsWith(".properties")) { String status = load(file).getProperty("status"); if (!"DONE".equals(status) && !"SUPERSEDED".equals(status)) result.add(file.getName().substring(0, file.getName().length() - 11)); }
        Collections.sort(result); return Collections.unmodifiableList(result);
    }

    private static Result conflict(File state, Job job, String message) throws IOException { finish(state, job, "CONFLICT", message); return result(Result.Status.CONFLICT, message, 0, job.id); }
    private static Result result(Result.Status status, String message, int count, String id) { return new Result(status, message, count, id); }

    private static RemoteView remoteView(RemoteStore remote, String farm) throws Exception {
        Map<String, RemoteFile> all = remote.list(); if (all == null) throw new IOException("Remote list returned null");
        Map<String, RemoteFile> entries = new TreeMap<>();
        for (Map.Entry<String, RemoteFile> item : all.entrySet()) {
            RemoteFile file = item.getValue(); if (file == null || !item.getKey().equals(file.path)) throw new IOException("Remote list key/path mismatch");
            String[] parts = file.path.split("/", -1);
            if (parts.length < 3 || !farm.equals(parts[parts.length - 2]) || !standardNames(farm).contains(parts[parts.length - 1])) continue;
            validateRemotePath(file.path);
            if (!file.path.contains("StardewValley/Saves/")) throw new IOException("Unexpected Stardew cloud save prefix");
            if (file.size > MAX_FILE) throw new IOException("Remote standard file exceeds size limit");
            entries.put(file.path, file);
        }
        RemoteView view = new RemoteView(entries, farm);
        return view;
    }

    /** A retry may only observe each cloud file at its old baseline or intended snapshot hash. */
    private static boolean resumableUpload(Snapshot local, RemoteView remote, Properties baseline) {
        Map<String, String> localHashes = local.hashes();
        for (RemoteFile file : remote.files.values()) {
            String name = file.path.substring(file.path.lastIndexOf('/') + 1);
            if (!file.sha1.equals(localHashes.get(name)) && !file.sha1.equals(baseline.getProperty("remote." + name))) return false;
        }
        for (String key : baseline.stringPropertyNames()) if (key.startsWith("remote.") && !remote.byName.containsKey(key.substring(7))) return false;
        return !local.files.isEmpty();
    }

    private static void validateRemotePath(String path) throws IOException {
        if (path.indexOf('\\') >= 0 || path.length() > 4096) throw new IOException("Invalid cloud path");
        for (int i = 0; i < path.length(); i++) if (Character.isISOControl(path.charAt(i))) throw new IOException("Control character in cloud path");
        for (String part : path.split("/", -1)) if (part.isEmpty() || part.equals(".") || part.equals("..")) throw new IOException("Traversal or empty cloud path component");
    }

    private static String newPath(RemoteView view, String farm, String name) {
        String directory = null;
        for (String path : view.files.keySet()) if (directory == null || path.contains("%WinAppDataRoaming%")) { directory = path.substring(0, path.lastIndexOf('/') + 1); if (path.contains("%WinAppDataRoaming%")) break; }
        return (directory == null ? NEW_FARM_PREFIX + farm + "/" : directory) + name;
    }

    private static void assertRemote(RemoteView expected, RemoteView actual, String message) throws IOException {
        if (!expected.identity().equals(actual.identity())) throw new IOException(message + "; no further cloud writes permitted");
    }

    private static byte[] checkedDownload(RemoteStore remote, RemoteFile file) throws Exception {
        byte[] data = remote.download(file.path);
        if (data == null || data.length > MAX_FILE || data.length != file.size || !digest(data).equals(file.sha1)) throw new IOException("Cloud download hash/size mismatch: " + file.path);
        return data;
    }

    private static void backupRemote(File destination, RemoteView view, RemoteStore remote) throws Exception {
        mkdir(destination); Properties index = new Properties();
        for (RemoteFile file : view.files.values()) {
            String name = digest(file.path.getBytes(StandardCharsets.UTF_8));
            writeBytes(new File(destination, name), checkedDownload(remote, file));
            index.setProperty(name + ".path", file.path); index.setProperty(name + ".sha1", file.sha1);
        }
        atomicProperties(new File(destination, "index.properties"), index);
    }

    private void requireLiveUnchanged(String farm, Snapshot expected) throws IOException {
        if (!readSnapshot(farmDirectory(farm), farm, false).fingerprint().equals(expected.fingerprint())) throw new IOException("Live save changed after snapshot; stop or defer sync");
    }

    private static Snapshot readSnapshot(File directory, String farm, boolean required) throws IOException {
        rejectLink(directory);
        if (!directory.exists()) { if (required) throw new IOException("Snapshot directory is missing"); return new Snapshot(new TreeMap<>()); }
        if (!directory.isDirectory()) throw new IOException("Save path is not a directory");
        Map<String, byte[]> files = new TreeMap<>();
        for (String name : standardNames(farm)) {
            File file = child(directory, name); rejectLink(file);
            if (!file.exists()) continue;
            if (!file.isFile() || file.length() > MAX_FILE) throw new IOException("Invalid standard save file: " + name);
            long modified = file.lastModified(), size = file.length();
            byte[] bytes = readBounded(file);
            if (size != bytes.length || size != file.length() || modified != file.lastModified()) throw new IOException("Save was modified during snapshot");
            SaveValidator.validate(name, farm, bytes);
            files.put(name, bytes);
        }
        if ((required || !files.isEmpty()) && !(files.containsKey(farm) && files.containsKey("SaveGameInfo"))) throw new IOException("Farm requires both its main file and SaveGameInfo");
        Snapshot snapshot = new Snapshot(files);
        for (Map.Entry<String, byte[]> entry : files.entrySet()) if (!digest(readBounded(new File(directory, entry.getKey()))).equals(digest(entry.getValue()))) throw new IOException("Save changed while snapshot was being completed");
        return snapshot;
    }

    private static void writeSnapshot(File directory, Snapshot snapshot) throws IOException { mkdir(directory); for (Map.Entry<String, byte[]> file : snapshot.files.entrySet()) writeBytes(child(directory, file.getKey()), file.getValue()); }
    private static Set<String> standardNames(String farm) { return new LinkedHashSet<>(Arrays.asList(farm, "SaveGameInfo", farm + "_old", "SaveGameInfo_old")); }
    private static boolean isFarm(String farm) {
        if (farm == null || farm.length() > 160 || !farm.matches(".+_[0-9]+") || farm.equalsIgnoreCase("QuickSave")) return false;
        if (farm.indexOf('/') >= 0 || farm.indexOf('\\') >= 0 || farm.indexOf(':') >= 0 || farm.equals(".") || farm.equals("..") || farm.endsWith(".") || farm.endsWith(" ")) return false;
        for (int i = 0; i < farm.length(); i++) if (Character.isISOControl(farm.charAt(i))) return false;
        return true;
    }
    private static void validateFarm(String farm) { if (!isFarm(farm)) throw new IllegalArgumentException("Invalid standard farm folder; QuickSave and traversal paths are excluded"); }

    private File scopeDirectory() throws IOException { return mkdir(child(mkdir(child(mkdir(stateRoot), steamId)), platform)); }
    private File farmDirectory(String farm) { return child(savesRoot, farm); }
    private FarmLock lock(String farm) throws IOException { return new FarmLock(mkdir(child(scopeDirectory(), farm))); }
    private static File newBackup(File state, String job) throws IOException { return mkdir(child(mkdir(new File(state, "backups")), job + "-" + UUID.randomUUID())); }
    private static File canonical(File file) { try { return file.getCanonicalFile(); } catch (IOException e) { throw new IllegalArgumentException("Cannot resolve filesystem root", e); } }
    private static boolean contains(File parent, File file) { return file.toPath().startsWith(parent.toPath()); }
    private static File child(File parent, String name) {
        File file = new File(parent, name);
        if (!canonical(file).getParentFile().equals(canonical(parent))) throw new IllegalArgumentException("Path escaped its isolated parent");
        return file;
    }
    private static void rejectLink(File file) throws IOException { if (Files.isSymbolicLink(file.toPath())) throw new IOException("Symbolic links are forbidden in sync state and saves"); }
    private static File mkdir(File file) throws IOException { rejectLink(file); if (!file.isDirectory() && !file.mkdirs()) throw new IOException("Cannot create directory: " + file); return file; }
    private static File[] children(File file) throws IOException { if (!file.exists()) return new File[0]; rejectLink(file); File[] children = file.listFiles(); if (children == null) throw new IOException("Cannot list directory: " + file); return children; }
    private static Properties load(File file) throws IOException { rejectLink(file); Properties p = new Properties(); if (file.exists()) try (InputStream input = new FileInputStream(file)) { p.load(input); } return p; }
    private static byte[] readBounded(File file) throws IOException {
        rejectLink(file); if (!file.isFile() || file.length() > MAX_FILE) throw new IOException("Invalid or oversized standard file");
        try (InputStream input = new FileInputStream(file); ByteArrayOutputStream output = new ByteArrayOutputStream((int)Math.min(file.length(), 65536))) {
            byte[] buffer = new byte[65536]; int n; long size = 0;
            while ((n = input.read(buffer)) != -1) { size += n; if (size > MAX_FILE) throw new IOException("Standard file grew beyond size limit"); output.write(buffer, 0, n); }
            return output.toByteArray();
        }
    }
    private static void writeBytes(File file, byte[] bytes) throws IOException { mkdir(file.getParentFile()); rejectLink(file); try (FileOutputStream output = new FileOutputStream(file)) { output.write(bytes); output.getFD().sync(); } }
    private static void atomicProperties(File file, Properties properties) throws IOException {
        mkdir(file.getParentFile()); rejectLink(file); File temporary = child(file.getParentFile(), file.getName() + ".tmp-" + UUID.randomUUID());
        try {
            try (FileOutputStream output = new FileOutputStream(temporary)) { properties.store(output, "Cinderbox cloud durable state"); output.getFD().sync(); }
            Files.move(temporary.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally { Files.deleteIfExists(temporary.toPath()); }
    }
    private static void copyFile(File from, File to) throws IOException { rejectLink(from); rejectLink(to); if (!from.isFile()) throw new IOException("Copy source is not a regular file"); mkdir(to.getParentFile()); try (InputStream input = new FileInputStream(from); FileOutputStream output = new FileOutputStream(to)) { byte[] buffer = new byte[65536]; int n; while ((n = input.read(buffer)) != -1) output.write(buffer, 0, n); output.getFD().sync(); } }
    private static void copyTree(File from, File to) throws IOException { rejectLink(from); if (!from.isDirectory()) throw new IOException("Directory copy source missing"); mkdir(to); for (File child : children(from)) { rejectLink(child); File destination = child(to, child.getName()); if (child.isDirectory()) copyTree(child, destination); else copyFile(child, destination); } }
    private static File swapSibling(File destination, String token, String suffix) throws IOException {
        if (token == null || !token.matches("[0-9a-fA-F-]{36}")) throw new IOException("Invalid directory swap identifier");
        return child(mkdir(destination.getParentFile()), "." + destination.getName() + ".cloud-" + suffix + "-" + token);
    }
    private static void cleanupSwap(File destination, String token) throws IOException {
        if (token == null) return; // Journals made before directory swaps have no sibling paths.
        deleteTree(swapSibling(destination, token, "stage"));
        deleteTree(swapSibling(destination, token, "retired"));
    }
    private static void replaceTree(File destination, File source, String token) throws IOException {
        rejectLink(destination); rejectLink(source);
        if (!source.isDirectory() || contains(canonical(source), canonical(destination)) || contains(canonical(destination), canonical(source)))
            throw new IOException("Invalid or overlapping directory swap paths");
        File staged = swapSibling(destination, token, "stage"), retired = swapSibling(destination, token, "retired");
        rejectLink(staged); rejectLink(retired);
        // Any previous incomplete attempt has an authoritative private source plus an
        // APPLYING journal. Rebuild the sibling stage before touching the live tree.
        deleteTree(staged);
        String expected = treeFingerprint(source);
        copyTree(source, staged);
        if (!expected.equals(treeFingerprint(source)) || !expected.equals(treeFingerprint(staged)))
            throw new IOException("Same-filesystem directory staging verification failed");
        if (destination.exists()) {
            deleteTree(retired);
            Files.move(destination.toPath(), retired.toPath(), StandardCopyOption.ATOMIC_MOVE);
        }
        try {
            Files.move(staged.toPath(), destination.toPath(), StandardCopyOption.ATOMIC_MOVE);
            if (!expected.equals(treeFingerprint(destination))) throw new IOException("Published directory failed verification");
        } catch (IOException publishFailure) {
            if (!destination.exists() && retired.exists()) {
                try { Files.move(retired.toPath(), destination.toPath(), StandardCopyOption.ATOMIC_MOVE); }
                catch (IOException rollbackFailure) { publishFailure.addSuppressed(rollbackFailure); }
            }
            throw publishFailure;
        }
        deleteTree(retired);
    }
    private static void deleteTree(File file) throws IOException { rejectLink(file); if (!file.exists()) return; if (file.isDirectory()) for (File child : children(file)) deleteTree(child); Files.delete(file.toPath()); }
    private static String treeFingerprint(File root) throws IOException { Map<String, String> entries = new TreeMap<>(); if (root.exists()) treeHashes(root, root, entries); return fingerprint(entries); }
    private static void treeHashes(File root, File directory, Map<String, String> entries) throws IOException { rejectLink(directory); for (File file : children(directory)) { rejectLink(file); String name = root.toPath().relativize(file.toPath()).toString().replace(File.separatorChar, '/'); if (file.isDirectory()) { entries.put(name + "/", "directory"); treeHashes(root, file, entries); } else { try (InputStream input = new FileInputStream(file)) { MessageDigest d = newDigest(); byte[] b = new byte[65536]; int n; while ((n = input.read(b)) != -1) d.update(b, 0, n); entries.put(name, hex(d.digest())); } } } }
    private static String fingerprint(Map<String, String> values) { MessageDigest d = newDigest(); for (Map.Entry<String, String> e : new TreeMap<>(values).entrySet()) { d.update(e.getKey().getBytes(StandardCharsets.UTF_8)); d.update((byte)0); d.update(e.getValue().getBytes(StandardCharsets.UTF_8)); d.update((byte)'\n'); } return hex(d.digest()); }
    public static String sha1(byte[] bytes) { return digest(bytes); }
    private static String digest(byte[] bytes) { return hex(newDigest().digest(bytes)); }
    private static MessageDigest newDigest() { try { return MessageDigest.getInstance("SHA-1"); } catch (NoSuchAlgorithmException e) { throw new AssertionError(e); } }
    private static String hex(byte[] bytes) { StringBuilder s = new StringBuilder(bytes.length * 2); for (byte b : bytes) s.append(String.format(Locale.ROOT, "%02x", b & 255)); return s.toString(); }

    private static final class Snapshot {
        final SortedMap<String, byte[]> files;
        Snapshot(Map<String, byte[]> files) { SortedMap<String, byte[]> copy = new TreeMap<>(); for (Map.Entry<String, byte[]> e : files.entrySet()) copy.put(e.getKey(), e.getValue().clone()); this.files = Collections.unmodifiableSortedMap(copy); }
        SortedMap<String, String> hashes() { SortedMap<String, String> values = new TreeMap<>(); for (Map.Entry<String, byte[]> e : files.entrySet()) values.put(e.getKey(), digest(e.getValue())); return values; }
        String fingerprint() { return CloudSyncCore.fingerprint(hashes()); }
    }
    private static final class RemoteView {
        final SortedMap<String, RemoteFile> files; final SortedMap<String, List<RemoteFile>> byName = new TreeMap<>(); final boolean ambiguous;
        RemoteView(Map<String, RemoteFile> files, String farm) {
            this.files = Collections.unmodifiableSortedMap(new TreeMap<>(files)); boolean differs = false;
            for (RemoteFile file : this.files.values()) { String name = file.path.substring(file.path.lastIndexOf('/') + 1); byName.computeIfAbsent(name, key -> new ArrayList<>()).add(file); }
            for (List<RemoteFile> copies : byName.values()) { copies.sort(Comparator.comparing((RemoteFile f) -> !f.path.contains("%WinAppDataRoaming%")).thenComparing(f -> f.path)); for (RemoteFile f : copies) if (!f.sha1.equals(copies.get(0).sha1) || f.size != copies.get(0).size) differs = true; }
            ambiguous = differs;
        }
        SortedMap<String, String> hashes() { SortedMap<String, String> values = new TreeMap<>(); for (Map.Entry<String, List<RemoteFile>> e : byName.entrySet()) values.put(e.getKey(), e.getValue().get(0).sha1); return values; }
        String fingerprint() { return CloudSyncCore.fingerprint(hashes()); }
        SortedMap<String, String> identity() { SortedMap<String, String> values = new TreeMap<>(); for (RemoteFile file : files.values()) values.put(file.path, file.sha1 + ":" + file.size); return values; }
    }
    private static final class Job {
        final String id, fingerprint, sourceId; final File snapshot; final boolean uploadOnly, reconciliationAware; final long sourceSequence, sourceFence; String operation = "";
        Job(String id, File snapshot, String fingerprint, boolean uploadOnly, String sourceId, long sourceSequence, long sourceFence, boolean reconciliationAware) {
            this.id=id; this.snapshot=snapshot; this.fingerprint=fingerprint; this.uploadOnly=uploadOnly; this.sourceId=sourceId; this.sourceSequence=sourceSequence; this.sourceFence=sourceFence; this.reconciliationAware=reconciliationAware;
        }
    }
    private static final class FarmLock implements AutoCloseable {
        final File directory; final FileChannel channel; final FileLock lock;
        FarmLock(File directory) throws IOException { this.directory = directory; File file = new File(directory, ".lock"); rejectLink(file); channel = FileChannel.open(file.toPath(), StandardOpenOption.CREATE, StandardOpenOption.WRITE); FileLock acquired; try { acquired = channel.tryLock(); } catch (OverlappingFileLockException e) { channel.close(); throw new IOException("Farm sync is already running", e); } if (acquired == null) { channel.close(); throw new IOException("Farm sync is already running"); } lock = acquired; }
        public void close() throws IOException { try { lock.release(); } finally { channel.close(); } }
    }
}
