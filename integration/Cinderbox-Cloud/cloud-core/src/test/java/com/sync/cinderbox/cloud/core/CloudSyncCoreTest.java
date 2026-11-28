package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.GZIPOutputStream;

/** Dependency-free integration checks. Every byte is fake data in a fresh temporary directory. */
public final class CloudSyncCoreTest {
    private static final String FARM = "Tester_123456", ACCOUNT = "76561198000000001";
    private static int assertions;
    private static final List<Path> temporaryRoots = new ArrayList<>();

    public static void main(String[] args) throws Exception {
        try {
            initialUploadAndBaseline();
            conflictAndPolicies();
            savedSnapshotAndDurableRetry();
            downloadRestoreAndCrashRecovery();
            integrityAndTraversal();
            scopeIsolation();
            cloudRaceStopsWrites();
            partialExistingUploadAndDuplicatePaths();
            invalidXmlStopsTransferAndRestore();
            gzipRoundTripRetainsRawBytes();
            assertions += StalePendingCrashTest.run();
            assertions += AcceptanceProtectionTest.run();
            SaveValidatorTest.run();
            DirectorySwapTest.run();
            SaveDetailsTest.run();
            System.out.println("PASS: " + assertions + " assertions; fake remote only; all test roots temporary");
        } finally { for (Path root : temporaryRoots) remove(root.toFile()); }
    }

    private static void initialUploadAndBaseline() throws Exception {
        Fixture f = fixture(); f.local("local-v1"); write(new File(f.farm, "mod-extra.json"), "preserved"); write(new File(f.saves, "QuickSave/anything"), "skip");
        Result first = f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote);
        equal(first.status, Result.Status.UPLOADED, "new local farm uploads");
        equal(first.changedFiles, 2, "only two standard files uploaded");
        equal(f.remote.data.size(), 2, "extra and QuickSave excluded");
        check(f.remote.data.containsKey(path(FARM)), "canonical Companion fallback used");
        equal(f.core.listFarmNames(), Collections.singletonList(FARM), "only standard farms listed");
        equal(f.core.pendingJobIds(FARM).size(), 0, "successful durable job finished");
        check(f.core.listBackups(FARM).size() == 1, "verified local backup offered");
        equal(f.reopen().syncFarm(FARM, ConflictPolicy.ABORT, f.remote).status, Result.Status.NO_CHANGES, "baseline survives fresh core instance");
        int uploads = f.remote.uploads; f.local("local-v2");
        equal(f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote).status, Result.Status.UPLOADED, "one-sided local change uploads");
        equal(f.remote.uploads, uploads + 1, "hash comparison skips unchanged info file");
        equal(text(f.remote.data.get(path(FARM))), "local-v2", "changed bytes reached fake cloud");
    }

    private static void conflictAndPolicies() throws Exception {
        Fixture f = fixture(); f.local("baseline"); f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote);
        f.local("local-change"); f.remote.put(path(FARM), "remote-change"); int writes = f.remote.uploads;
        equal(f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote).status, Result.Status.CONFLICT, "two-sided change aborts");
        equal(f.remote.uploads, writes, "conflict writes no cloud bytes"); equal(read(new File(f.farm, FARM)), "local-change", "conflict preserves local bytes");
        equal(f.core.pendingJobIds(FARM).size(), 1, "conflict snapshot stays queued");
        equal(f.core.retryPending(FARM, ConflictPolicy.LOCAL_WINS, f.remote).status, Result.Status.UPLOADED, "explicit local wins resolves queued conflict");
        f.local("other-local"); f.remote.put(path(FARM), "other-remote");
        equal(f.core.syncFarm(FARM, ConflictPolicy.REMOTE_WINS, f.remote).status, Result.Status.DOWNLOADED, "explicit remote wins restores remote");
        equal(read(new File(f.farm, FARM)), "other-remote", "remote winner committed");
    }

    private static void savedSnapshotAndDurableRetry() throws Exception {
        Fixture f = fixture(); f.local("game-has-already-advanced"); File event = new File(f.root, "immutable-event"); makeFarm(event, "saved-event-v1");
        f.remote.failAfterUpload = true;
        fails(() -> f.core.syncSnapshot(FARM, event, ConflictPolicy.ABORT, f.remote), "network failure surfaces");
        equal(f.core.pendingJobIds(FARM).size(), 1, "failed upload persists queue");
        makeFarm(event, "external-snapshot-now-different");
        Result retry = f.reopen().retryPending(FARM, ConflictPolicy.ABORT, f.remote);
        equal(retry.status, Result.Status.UPLOADED, "partial new-farm upload resumes from durable snapshot");
        equal(text(f.remote.data.get(path(FARM))), "saved-event-v1", "retry never recaptures live or caller snapshot");
        equal(read(new File(f.farm, FARM)), "game-has-already-advanced", "Saved-event upload never overwrites live save");
        f.remote.put(path(FARM), "cloud-later"); File event2 = new File(f.root, "immutable-event-2"); makeFarm(event2, "saved-event-v1");
        equal(f.core.syncSnapshot(FARM, event2, ConflictPolicy.REMOTE_WINS, f.remote).status, Result.Status.CONFLICT, "online remote restore is deferred");
        equal(read(new File(f.farm, FARM)), "game-has-already-advanced", "deferred restore preserves running game's data");
        File event3 = new File(f.root, "immutable-event-3"); makeFarm(event3, "cloud-later");
        equal(f.core.syncSnapshot(FARM, event3, ConflictPolicy.ABORT, f.remote).status, Result.Status.NO_CHANGES, "newer already-reconciled event completes");
        equal(f.core.pendingJobIds(FARM).size(), 0, "older conflicting snapshots are superseded, not later uploaded backwards");
    }

    private static void downloadRestoreAndCrashRecovery() throws Exception {
        Fixture f = fixture(); f.local("before-download"); write(new File(f.farm, "nested/mod.txt"), "extra"); f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote);
        f.remote.put(path(FARM), "downloaded-version");
        equal(f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote).status, Result.Status.DOWNLOADED, "remote-only change downloads");
        equal(read(new File(f.farm, FARM)), "downloaded-version", "downloaded bytes checked and committed");
        equal(read(new File(f.farm, "nested/mod.txt")), "extra", "unrelated files preserved");
        File scope = f.scope(); Properties journal = properties(new File(scope, "download-transaction.properties"));
        String beforeBackup = journal.getProperty("backup");
        f.local("pending-local-change"); f.remote.put(path(FARM), "pending-remote-change");
        equal(f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote).status, Result.Status.CONFLICT, "old pending snapshot created before restore");
        String staleJob = f.core.pendingJobIds(FARM).get(0);
        equal(f.core.restoreBackup(FARM, beforeBackup).status, Result.Status.DOWNLOADED, "public backup restore works");
        equal(read(new File(f.farm, FARM)), "before-download", "selected backup restored");
        equal(properties(new File(scope, "baseline.properties")).getProperty("schema"), "0", "backup restore invalidates content baseline while retaining reconciliation fence");
        equal(f.core.pendingJobIds(FARM).size(), 0, "backup restore removes stale snapshots from retry queue");
        equal(properties(new File(new File(scope, "queue"), staleJob + ".properties")).getProperty("status"), "SUPERSEDED", "restored local state cannot later be rolled back by stale pending upload");
        check(f.core.listBackups(FARM).size() >= 3, "restore first backed up current local state");
        // Simulate power loss after a partly applied directory operation. Journal recovery is offline.
        journal.setProperty("state", "APPLYING"); store(new File(scope, "download-transaction.properties"), journal);
        write(new File(f.farm, FARM), "partly-applied-corruption");
        equal(f.reopen().recover(), 1, "interrupted directory transaction recovered");
        equal(read(new File(f.farm, FARM)), "before-download", "recovery restores complete old directory");
        equal(read(new File(f.farm, "nested/mod.txt")), "extra", "recovery retains old unrelated files");
        equal(f.reopen().recover(), 0, "recovery is idempotent");
        Fixture empty = fixture(); empty.remote.put(path(FARM), "cloud-only"); empty.remote.put(path("SaveGameInfo"), "info");
        equal(empty.core.syncFarm(FARM, ConflictPolicy.ABORT, empty.remote).status, Result.Status.DOWNLOADED, "cloud-only farm can be restored");
        Properties absentJournal = properties(new File(empty.scope(), "download-transaction.properties")); absentJournal.setProperty("state", "APPLYING"); store(new File(empty.scope(), "download-transaction.properties"), absentJournal);
        equal(empty.reopen().recover(), 1, "absent-before transaction rollback executes"); check(!empty.farm.exists(), "rollback restores original directory absence");
    }

    private static void integrityAndTraversal() throws Exception {
        Fixture f = fixture(); f.local("safe");
        for (String name : Arrays.asList("../Tester_1", "QuickSave", "a/Tester_1", "a\\Tester_1", "bad:Tester_1", ".._1/other")) fails(() -> f.core.syncFarm(name, ConflictPolicy.LOCAL_WINS, f.remote), "farm traversal rejected: " + name);
        fails(() -> f.core.syncSnapshot(FARM, f.farm, ConflictPolicy.LOCAL_WINS, f.remote), "live farm cannot masquerade as immutable event");
        f.remote.put(path(FARM), "bad-hash-source"); f.remote.put(path("SaveGameInfo"), "info"); f.remote.corruptDownloads = true;
        fails(() -> f.core.syncFarm(FARM, ConflictPolicy.REMOTE_WINS, f.remote), "cloud hash mismatch refuses restore");
        equal(read(new File(f.farm, FARM)), "safe", "failed cloud verification changed no live bytes");
        Fixture backup = fixture(); backup.local("backup-original"); backup.core.syncFarm(FARM, ConflictPolicy.ABORT, backup.remote);
        String id = backup.core.listBackups(FARM).get(0); Properties marker = properties(new File(new File(new File(backup.scope(), "backups"), id), "backup-ready.properties"));
        write(new File(new File(new File(new File(backup.scope(), "backups"), id), marker.getProperty("candidate")), FARM), "tampered");
        fails(() -> backup.core.restoreBackup(FARM, id), "backup hash mismatch refuses restore");
        equal(read(new File(backup.farm, FARM)), "backup-original", "failed backup verification preserves current files");
        fails(() -> backup.core.restoreBackup(FARM, "../../escape"), "backup ID traversal rejected");
    }

    private static void scopeIsolation() throws Exception {
        Fixture f = fixture(); f.local("account-one"); f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote);
        CloudSyncCore otherAccount = new CloudSyncCore(f.state, f.saves, "76561198000000002", "desktop");
        CloudSyncCore otherPlatform = new CloudSyncCore(f.state, f.saves, ACCOUNT, "mobile");
        equal(otherAccount.listBackups(FARM).size(), 0, "account backups isolated"); equal(otherPlatform.listBackups(FARM).size(), 0, "platform backups isolated");
        equal(otherAccount.pendingJobIds(FARM).size(), 0, "account queue isolated");
        fails(() -> new CloudSyncCore(f.state, f.state, ACCOUNT, "desktop"), "state cannot overlap saves");
        Fixture linux = fixture(); linux.local("new-local"); String prefix = "%LinuxHome%/.config/StardewValley/Saves/" + FARM + "/";
        linux.remote.put(prefix + FARM, "old-linux"); linux.remote.put(prefix + "SaveGameInfo", "info");
        equal(linux.core.syncFarm(FARM, ConflictPolicy.LOCAL_WINS, linux.remote).status, Result.Status.UPLOADED, "existing Linux cloud paths supported");
        equal(text(linux.remote.data.get(prefix + FARM)), "new-local", "existing raw cloud prefix preserved"); check(!linux.remote.data.containsKey(path(FARM)), "no accidental Windows duplicate created");
    }

    private static void cloudRaceStopsWrites() throws Exception {
        Fixture f = fixture(); f.local("new-local"); f.remote.put(path(FARM), "old-remote"); f.remote.put(path("SaveGameInfo"), "info");
        f.remote.mutateDuringBackup = true;
        fails(() -> f.core.syncFarm(FARM, ConflictPolicy.LOCAL_WINS, f.remote), "cloud race during backup aborts");
        equal(f.remote.uploads, 0, "race detected before first cloud write"); equal(read(new File(f.farm, FARM)), "new-local", "race does not alter live save");
    }

    private static void partialExistingUploadAndDuplicatePaths() throws Exception {
        Fixture f = fixture(); f.local("baseline"); f.core.syncFarm(FARM, ConflictPolicy.ABORT, f.remote);
        File event = new File(f.root, "event"); makeFarm(event, "new-main"); write(new File(event, "SaveGameInfo"), "new-info");
        f.remote.failAfterUpload = true;
        fails(() -> f.core.syncSnapshot(FARM,event,ConflictPolicy.ABORT,f.remote), "existing cloud update interrupted after one commit");
        equal(f.reopen().retryPending(FARM,ConflictPolicy.ABORT,f.remote).status,Result.Status.UPLOADED,"partial upload resumes only at baseline/intended hashes");
        equal(text(f.remote.data.get(path(FARM))),"new-main","resumed main bytes correct"); equal(text(f.remote.data.get(path("SaveGameInfo"))),"new-info","resumed info bytes correct");
        Fixture duplicates = fixture(); duplicates.local("new");
        String other="%LinuxHome%/.config/StardewValley/Saves/"+FARM+"/";
        duplicates.remote.put(path(FARM),"old");duplicates.remote.put(path("SaveGameInfo"),"info");
        duplicates.remote.put(other+FARM,"old");duplicates.remote.put(other+"SaveGameInfo","info");
        equal(duplicates.core.syncFarm(FARM,ConflictPolicy.LOCAL_WINS,duplicates.remote).status,Result.Status.UPLOADED,"identical duplicate paths updated consistently");
        equal(text(duplicates.remote.data.get(other+FARM)),"new","Linux duplicate raw path preserved"); equal(text(duplicates.remote.data.get(path(FARM))),"new","Windows duplicate raw path preserved");
        duplicates.remote.put(other+FARM,"different-duplicate"); int before=duplicates.remote.uploads;
        equal(duplicates.core.syncFarm(FARM,ConflictPolicy.LOCAL_WINS,duplicates.remote).status,Result.Status.CONFLICT,"different duplicate paths require explicit external resolution");
        equal(duplicates.remote.uploads,before,"ambiguous duplicate cloud paths never overwritten");
    }

    private static Fixture fixture() throws IOException { Path root = Files.createTempDirectory("cinderbox-cloud-core-test-"); temporaryRoots.add(root); return new Fixture(root.toFile()); }
    private static final class Fixture {
        final File root, state, saves, farm; final FakeRemote remote = new FakeRemote(); final CloudSyncCore core;
        Fixture(File root) { this.root=root; state=new File(root,"state"); saves=new File(root,"SavesCloud"); farm=new File(saves,FARM); core=reopen(); }
        CloudSyncCore reopen() { return new CloudSyncCore(state,saves,ACCOUNT,"desktop"); }
        void local(String version) throws IOException { makeFarm(farm,version); }
        File scope() { return new File(new File(new File(state,ACCOUNT),"desktop"),FARM); }
    }
    private static final class FakeRemote implements RemoteStore {
        final SortedMap<String, byte[]> data = new TreeMap<>(); int uploads; boolean failAfterUpload, corruptDownloads, mutateDuringBackup;
        void put(String path,String bytes) { data.put(path,saveBytes(path.substring(path.lastIndexOf('/')+1),bytes)); }
        public Map<String, RemoteFile> list() { Map<String,RemoteFile> view=new TreeMap<>(); for(Map.Entry<String,byte[]> e:data.entrySet()) view.put(e.getKey(),new RemoteFile(e.getKey(),CloudSyncCore.sha1(e.getValue()),e.getValue().length,0)); return view; }
        public byte[] download(String path) throws IOException { byte[] bytes=data.get(path); if(bytes==null)throw new IOException("missing fake cloud file"); byte[] copy=bytes.clone(); if(mutateDuringBackup) { mutateDuringBackup=false; put(path,"concurrent-cloud-change"); } return corruptDownloads ? "corrupt".getBytes(StandardCharsets.UTF_8) : copy; }
        public void upload(String path,byte[] bytes) throws IOException { uploads++; data.put(path,bytes.clone()); if(failAfterUpload) { failAfterUpload=false; throw new IOException("injected connection loss after remote commit"); } }
    }
    private interface Checked { void run() throws Exception; }
    private static void fails(Checked task,String message) throws Exception { try { task.run(); } catch(Exception expected) { assertions++; return; } throw new AssertionError("Expected rejection: "+message); }
    private static void check(boolean value,String message) { assertions++; if(!value)throw new AssertionError(message); }
    private static void equal(Object actual,Object expected,String message) { check(Objects.equals(actual,expected),message+" (actual="+actual+", expected="+expected+")"); }
    private static String path(String name) { return CloudSyncCore.NEW_FARM_PREFIX+FARM+"/"+name; }
    private static void makeFarm(File directory,String main) throws IOException { write(new File(directory,FARM),main); write(new File(directory,"SaveGameInfo"),"info"); }
    private static void write(File file,String value) throws IOException { Files.createDirectories(file.getParentFile().toPath()); Files.write(file.toPath(),saveBytes(file.getName(),value)); }
    private static String read(File file) throws IOException { return text(Files.readAllBytes(file.toPath())); }
    private static String text(byte[] bytes) {
        String xml = new String(bytes,StandardCharsets.UTF_8);
        for (String root : Arrays.asList("SaveGame", "Farmer")) {
            String start="<"+root+"><testVersion>", end="</testVersion></"+root+">";
            if(xml.startsWith(start)&&xml.endsWith(end)) return xml.substring(start.length(),xml.length()-end.length()).replace("&lt;","<").replace("&gt;",">").replace("&amp;","&");
        }
        return xml;
    }
    private static byte[] saveBytes(String name,String payload) {
        String root=FARM.equals(name)||(FARM+"_old").equals(name)?"SaveGame":("SaveGameInfo".equals(name)||"SaveGameInfo_old".equals(name)?"Farmer":null);
        if(root==null)return payload.getBytes(StandardCharsets.UTF_8);
        return ("<"+root+"><testVersion>"+payload.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")+"</testVersion></"+root+">").getBytes(StandardCharsets.UTF_8);
    }
    private static void invalidXmlStopsTransferAndRestore() throws Exception {
        Fixture f=fixture();f.local("safe-xml");
        Files.write(new File(f.farm,FARM).toPath(),"<SaveGame>unfinished".getBytes(StandardCharsets.UTF_8));
        fails(()->f.core.syncFarm(FARM,ConflictPolicy.LOCAL_WINS,f.remote),"malformed local XML cannot upload even with valid size/hash");
        equal(f.remote.uploads,0,"malformed local XML causes no cloud write");
        f.local("safe-xml");
        f.remote.data.put(path(FARM),"<Farmer/>".getBytes(StandardCharsets.UTF_8));f.remote.put(path("SaveGameInfo"),"info");
        fails(()->f.core.syncFarm(FARM,ConflictPolicy.REMOTE_WINS,f.remote),"valid-hash remote XML with wrong root cannot restore");
        equal(read(new File(f.farm,FARM)),"safe-xml","invalid remote XML changed no live bytes");
        equal(f.remote.uploads,0,"invalid remote XML causes no cloud write");
    }
    private static void gzipRoundTripRetainsRawBytes() throws Exception {
        Fixture f=fixture();f.local("gzip-info");
        byte[] first=gzip(saveBytes(FARM,"gzip-main-one"));Files.write(new File(f.farm,FARM).toPath(),first);
        equal(f.core.syncFarm(FARM,ConflictPolicy.ABORT,f.remote).status,Result.Status.UPLOADED,"GZIP standard XML validates and uploads");
        check(Arrays.equals(first,f.remote.data.get(path(FARM))),"upload retained original compressed bytes");
        byte[] second=gzip(saveBytes(FARM,"gzip-main-two"));f.remote.data.put(path(FARM),second.clone());
        equal(f.core.syncFarm(FARM,ConflictPolicy.ABORT,f.remote).status,Result.Status.DOWNLOADED,"GZIP remote XML validates and restores");
        check(Arrays.equals(second,Files.readAllBytes(new File(f.farm,FARM).toPath())),"download retained original compressed bytes");
    }
    private static byte[] gzip(byte[] raw) throws IOException { ByteArrayOutputStream out=new ByteArrayOutputStream();try(GZIPOutputStream gzip=new GZIPOutputStream(out)){gzip.write(raw);}return out.toByteArray(); }
    private static Properties properties(File file) throws IOException { Properties p=new Properties(); try(InputStream input=new FileInputStream(file)){p.load(input);}return p; }
    private static void store(File file,Properties p) throws IOException { try(OutputStream output=new FileOutputStream(file)){p.store(output,"test simulated crash");} }
    private static void remove(File file) throws IOException { if(!file.exists())return; if(file.isDirectory()) {File[] children=file.listFiles(); if(children!=null)for(File child:children)remove(child);}Files.delete(file.toPath()); }
}
