package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.GZIPOutputStream;

/** Independent acceptance fixtures: temporary files, synthetic save bytes, and no network. */
public final class AcceptanceProtectionTest {
    private static final String FARM = "Acceptance_24680", ACCOUNT = "76561198000000001";
    private static int assertions;

    public static void main(String[] args) throws Exception {
        int count = run();
        System.out.println("PASS AcceptanceProtectionTest: " + count + " assertions; first conflict and complete old-cloud backups; fake remote only");
    }

    static int run() throws Exception {
        assertions = 0;
        firstDifferentCompleteFarmAborts();
        completeOldCloudBackup(false);
        completeOldCloudBackup(true);
        return assertions;
    }

    private static void firstDifferentCompleteFarmAborts() throws Exception {
        try (Fixture fixture = new Fixture()) {
            Map<String, byte[]> local = fixture.local("local-first");
            Map<String, byte[]> cloud = fixture.cloud("remote-first");
            check(!new File(fixture.scope, "baseline.properties").exists(), "fixture must have no common baseline");
            Result result = fixture.core.syncFarm(FARM, ConflictPolicy.ABORT, fixture.remote);
            equal(result.status, Result.Status.CONFLICT, "first different complete farms require an explicit choice");
            equal(result.changedFiles, 0, "initial conflict reports zero changes");
            equal(fixture.remote.uploads, 0, "initial conflict uploads no bytes");
            equal(fixture.remote.downloads, 0, "initial conflict does not start a restore or backup download");
            assertLive(fixture, local, "initial conflict preserves local");
            assertRemote(fixture, cloud, "initial conflict preserves remote");
            check(!new File(fixture.scope, "baseline.properties").exists(), "initial conflict cannot invent a common baseline");
            List<String> pending = fixture.core.pendingJobIds(FARM);
            equal(pending.size(), 1, "conflict keeps its immutable snapshot pending");
            equal(properties(new File(new File(fixture.scope, "queue"), pending.get(0) + ".properties")).getProperty("status"), "CONFLICT", "initial conflict is durably recorded");
            check(!new File(fixture.scope, "backups").exists(), "initial conflict creates no transfer backup");
        }
        System.out.println("PASS first no-baseline different complete farms: ABORT, zero uploads, unchanged local and remote bytes");
    }

    private static void completeOldCloudBackup(boolean interruptAfterCommit) throws Exception {
        try (Fixture fixture = new Fixture()) {
            Map<String, byte[]> local = fixture.local("replacement");
            Map<String, byte[]> cloudBefore = fixture.cloud("old-cloud");
            fixture.remote.failAfterFirstCommit = interruptAfterCommit;
            fixture.remote.beforeFirstUpload = () -> {
                File[] queued = new File(fixture.scope, "queue").listFiles((directory, name) -> name.endsWith(".properties"));
                equal(queued == null ? -1 : queued.length, 1, "first upload has one durable queued source");
                String currentJobId = properties(queued[0]).getProperty("id");
                assertCloudBefore(fixture.scope, currentJobId, cloudBefore);
                File[] backups = new File(fixture.scope, "backups").listFiles(File::isDirectory);
                Properties ready = properties(new File(backups[0], "backup-ready.properties"));
                equal(ready.getProperty("ready"), "true", "backup completion marker precedes the first remote write");
                equal(ready.getProperty("candidate"), "local-snapshot", "upload ready marker describes local recovery, not a remote restore");
            };
            String jobId;
            if (interruptAfterCommit) {
                boolean failed = false;
                try { fixture.core.syncFarm(FARM, ConflictPolicy.LOCAL_WINS, fixture.remote); }
                catch (IOException expected) { failed = true; }
                check(failed, "failure after a remote commit must surface");
                equal(fixture.remote.uploads, 1, "interruption fixture must stop after one committed file");
                List<String> pending = fixture.core.pendingJobIds(FARM);
                equal(pending.size(), 1, "interrupted upload remains durably pending");
                jobId = pending.get(0);
                Properties queued = properties(new File(new File(fixture.scope, "queue"), jobId + ".properties"));
                equal(queued.getProperty("status"), "FAILED", "interrupted job records failure");
                int changed = 0;
                for (Map.Entry<String, byte[]> entry : cloudBefore.entrySet())
                    if (!Arrays.equals(entry.getValue(), fixture.remote.data.get(entry.getKey()))) changed++;
                equal(changed, 1, "backup assertion runs after remote old bytes actually changed");
                check(!new File(fixture.scope, "baseline.properties").exists(), "interrupted first upload publishes no successful baseline");
                Map<String, byte[]> expectedRemote = copy(cloudBefore);
                String committedPath = fixture.remote.committedPaths.get(0);
                expectedRemote.put(committedPath, local.get(committedPath.substring(committedPath.lastIndexOf('/') + 1)));
                assertRemote(fixture, expectedRemote, "interrupted upload retains the expected partial remote state");
            } else {
                Result result = fixture.core.syncFarm(FARM, ConflictPolicy.LOCAL_WINS, fixture.remote);
                equal(result.status, Result.Status.UPLOADED, "explicit local choice completes upload");
                equal(result.changedFiles, 4, "all four different standard files are uploaded");
                equal(fixture.remote.uploads, 4, "success fixture commits all four standard files");
                jobId = result.transactionId;
                equal(properties(new File(fixture.scope, "baseline.properties")).getProperty("schema"), "1", "successful upload publishes a content baseline");
                Map<String, byte[]> expectedRemote = new TreeMap<>();
                for (Map.Entry<String, byte[]> entry : local.entrySet()) expectedRemote.put(path(entry.getKey()), entry.getValue());
                assertRemote(fixture, expectedRemote, "successful upload has replacement bytes");
            }
            assertLive(fixture, local, "upload preserves local");
            assertCloudBefore(fixture.scope, jobId, cloudBefore);
            if (interruptAfterCommit) {
                File[] backups = new File(fixture.scope, "backups").listFiles(File::isDirectory);
                check(!new File(backups[0], "cloud-after-complete").exists(), "interrupted operation cannot claim a complete after-image");
            }
        }
        System.out.println("PASS complete old-cloud backup after " + (interruptAfterCommit ? "first committed file then interruption" : "successful four-file upload"));
    }

    private static void assertCloudBefore(File scope, String jobId, Map<String, byte[]> expected) throws IOException {
        File[] backups = new File(scope, "backups").listFiles(File::isDirectory);
        equal(backups == null ? -1 : backups.length, 1, "one operation has one isolated backup directory");
        File backup = backups[0];
        check(backup.getName().startsWith(jobId + "-"), "backup belongs to the actual durable upload job");
        File before = new File(backup, "cloud-before");
        check(before.isDirectory(), "old-cloud backup directory exists");
        File indexFile = new File(before, "index.properties");
        check(indexFile.isFile(), "old-cloud backup has a completed index");
        Properties index = properties(indexFile);
        equal(index.size(), expected.size() * 2, "index records exactly path and SHA1 for all old standard files");
        Set<String> expectedFiles = new TreeSet<>(); expectedFiles.add("index.properties");
        for (Map.Entry<String, byte[]> entry : expected.entrySet()) {
            String digestName = CloudSyncCore.sha1(entry.getKey().getBytes(StandardCharsets.UTF_8));
            expectedFiles.add(digestName);
            equal(index.getProperty(digestName + ".path"), entry.getKey(), "backup index preserves raw remote path");
            equal(index.getProperty(digestName + ".sha1"), CloudSyncCore.sha1(entry.getValue()), "backup index preserves old remote SHA1");
            byte[] backedUp = Files.readAllBytes(new File(before, digestName).toPath());
            check(Arrays.equals(backedUp, entry.getValue()), "backup preserves every old byte, including compressed bytes: " + entry.getKey());
            equal(CloudSyncCore.sha1(backedUp), index.getProperty(digestName + ".sha1"), "stored backup bytes independently verify against index");
        }
        String[] actualFiles = before.list();
        check(actualFiles != null, "old-cloud backup can be enumerated");
        equal(new TreeSet<>(Arrays.asList(actualFiles)), expectedFiles, "backup contains all and only four old files plus index");
    }

    private static void assertLive(Fixture fixture, Map<String, byte[]> expected, String message) throws IOException {
        for (Map.Entry<String, byte[]> entry : expected.entrySet())
            check(Arrays.equals(Files.readAllBytes(new File(fixture.live, entry.getKey()).toPath()), entry.getValue()), message + ": " + entry.getKey());
    }

    private static void assertRemote(Fixture fixture, Map<String, byte[]> expected, String message) {
        equal(fixture.remote.data.keySet(), expected.keySet(), message + " file set");
        for (Map.Entry<String, byte[]> entry : expected.entrySet())
            check(Arrays.equals(fixture.remote.data.get(entry.getKey()), entry.getValue()), message + ": " + entry.getKey());
    }

    private static final class Fixture implements AutoCloseable {
        final File root, live, scope;
        final FakeRemote remote = new FakeRemote();
        final CloudSyncCore core;
        Fixture() throws IOException {
            root = Files.createTempDirectory("cinderbox-acceptance-protection-").toFile();
            File state = new File(root, "state"), saves = new File(root, "SavesCloud");
            live = new File(saves, FARM);
            scope = new File(new File(new File(state, ACCOUNT), "desktop"), FARM);
            core = new CloudSyncCore(state, saves, ACCOUNT, "desktop");
        }
        Map<String, byte[]> local(String version) throws IOException {
            Map<String, byte[]> files = standardBytes(version);
            Files.createDirectories(live.toPath());
            for (Map.Entry<String, byte[]> entry : files.entrySet()) Files.write(new File(live, entry.getKey()).toPath(), entry.getValue());
            return copy(files);
        }
        Map<String, byte[]> cloud(String version) throws IOException {
            Map<String, byte[]> files = standardBytes(version), expected = new TreeMap<>();
            for (Map.Entry<String, byte[]> entry : files.entrySet()) {
                String remotePath = path(entry.getKey());
                remote.data.put(remotePath, entry.getValue().clone());
                expected.put(remotePath, entry.getValue().clone());
            }
            return expected;
        }
        @Override public void close() throws IOException { remove(root); }
    }

    private static final class FakeRemote implements RemoteStore {
        final SortedMap<String, byte[]> data = new TreeMap<>();
        final List<String> committedPaths = new ArrayList<>();
        int uploads, downloads;
        boolean failAfterFirstCommit;
        BeforeUpload beforeFirstUpload;
        @Override public Map<String, RemoteFile> list() {
            Map<String, RemoteFile> result = new TreeMap<>();
            for (Map.Entry<String, byte[]> entry : data.entrySet())
                result.put(entry.getKey(), new RemoteFile(entry.getKey(), CloudSyncCore.sha1(entry.getValue()), entry.getValue().length, 0));
            return result;
        }
        @Override public byte[] download(String remotePath) throws IOException {
            downloads++; byte[] bytes = data.get(remotePath);
            if (bytes == null) throw new IOException("Missing synthetic remote file");
            return bytes.clone();
        }
        @Override public void upload(String remotePath, byte[] bytes) throws IOException {
            if (uploads == 0 && beforeFirstUpload != null) beforeFirstUpload.verify();
            uploads++; data.put(remotePath, bytes.clone()); committedPaths.add(remotePath);
            if (failAfterFirstCommit) { failAfterFirstCommit = false; throw new IOException("Injected interruption after remote commit"); }
        }
    }

    private interface BeforeUpload { void verify() throws IOException; }

    private static Map<String, byte[]> standardBytes(String version) throws IOException {
        Map<String, byte[]> files = new TreeMap<>();
        for (String name : Arrays.asList(FARM, "SaveGameInfo", FARM + "_old", "SaveGameInfo_old")) {
            String root = name.startsWith("SaveGameInfo") ? "Farmer" : "SaveGame";
            byte[] xml = ("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<" + root + "><testVersion>" + version + "-" + name + "-原字节</testVersion></" + root + ">\n").getBytes(StandardCharsets.UTF_8);
            if (name.endsWith("_old")) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                try (GZIPOutputStream gzip = new GZIPOutputStream(bytes)) { gzip.write(xml); }
                xml = bytes.toByteArray();
            }
            files.put(name, xml);
        }
        return files;
    }

    private static String path(String name) { return CloudSyncCore.NEW_FARM_PREFIX + FARM + "/" + name; }
    private static Map<String, byte[]> copy(Map<String, byte[]> source) {
        Map<String, byte[]> result = new TreeMap<>();
        for (Map.Entry<String, byte[]> entry : source.entrySet()) result.put(entry.getKey(), entry.getValue().clone());
        return result;
    }
    private static Properties properties(File file) throws IOException {
        Properties p = new Properties(); try (InputStream in = new FileInputStream(file)) { p.load(in); } return p;
    }
    private static void equal(Object actual, Object expected, String message) { check(Objects.equals(actual, expected), message + " (actual=" + actual + ", expected=" + expected + ")"); }
    private static void check(boolean value, String message) { assertions++; if (!value) throw new AssertionError(message); }
    private static void remove(File file) throws IOException {
        if (!file.exists()) return;
        if (file.isDirectory()) { File[] children = file.listFiles(); if (children != null) for (File child : children) remove(child); }
        Files.delete(file.toPath());
    }
}
