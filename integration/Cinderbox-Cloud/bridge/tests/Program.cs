using System.Security.Cryptography;
using System.Diagnostics;
using System.Text.Json;
using Cinderbox.CloudBridge.Core;

int passed = 0, skipped = 0;
void Test(string name, Action run)
{
    try { run(); }
    catch (SkipSignal ex) { skipped++; Console.WriteLine("SKIP " + name + ": " + ex.Message); return; }
    passed++;
    Console.WriteLine("PASS " + name);
}
void Check(bool condition, string message = "Assertion failed.")
{
    if (!condition) throw new Exception(message);
}
void Throws<T>(Action run) where T : Exception
{
    try { run(); } catch (T) { return; }
    throw new Exception("Expected " + typeof(T).Name);
}

Test("only cloud package enables bridge", () =>
{
    Check(BridgeContract.IsEnabled("com.sync.cinderbox"));
    foreach (string? value in new[] { null, "", "com.cinderbox.app", "COM.SYNC.CINDERBOX", "com.sync.cinderbox.evil" })
        Check(!BridgeContract.IsEnabled(value));
});

Test("path gate checks both actual paths and Android aliases", () =>
{
    string root = "/sdcard/StardewValley/desktop/SavesCloud";
    Check(PathGate.Evaluate(root, root).Allowed);
    Check(PathGate.Evaluate(root + "/", root.Replace("/sdcard", "/storage/emulated/0")).Allowed);
    Check(PathGate.Evaluate(root.Replace("desktop", "mobile"), root.Replace("desktop", "mobile")).Allowed);
    Check(!PathGate.Evaluate(root.Replace("SavesCloud", "Saves"), root).Allowed);
    Check(!PathGate.Evaluate(root, root.Replace("SavesCloud", "Saves")).Allowed);
    Check(!PathGate.Evaluate(root, root.Replace("desktop", "mobile")).Allowed);
    Check(!PathGate.Evaluate(null, root).Allowed);
    Check(!PathGate.Evaluate(root + "/../SavesCloud", root).Allowed);
});

Test("path mismatch writes evidence and invokes fatal handler", () =>
{
    using var fixture = new Fixture();
    string evidence = Path.Combine(fixture.Root, "path-gate.json");
    bool fatal = false;
    Throws<FatalSignal>(() => PathGate.Enforce(PathGate.Evaluate("/sdcard/StardewValley/desktop/Saves", null), evidence, "Saving", message =>
    { fatal = message == BridgeContract.FatalPathMessage; throw new FatalSignal(); }));
    Check(fatal && File.Exists(evidence));
    using var json = JsonDocument.Parse(File.ReadAllBytes(evidence));
    Check(json.RootElement.GetProperty("state").GetString() == "blocked");
    Check(json.RootElement.GetProperty("stage").GetString() == "Saving");
    Check(!File.Exists(evidence + ".tmp"));
});

Test("fatal handler runs even when evidence cannot be written", () =>
{
    using var fixture = new Fixture();
    bool fatal = false;
    Throws<FatalSignal>(() => PathGate.Enforce(PathGate.Evaluate(null, null), fixture.Root, "Entry", _ =>
    { fatal = true; throw new FatalSignal(); }));
    Check(fatal);
});

Test("standard current and backup files only with correct hashes", () =>
{
    using var fixture = new Fixture(backups: true);
    File.WriteAllText(Path.Combine(fixture.FarmRoot, "QuickSave"), "must not copy");
    Directory.CreateDirectory(Path.Combine(fixture.FarmRoot, "QuickSaveFolder"));
    File.WriteAllText(Path.Combine(fixture.FarmRoot, "other.xml"), "must not copy");
    PublishedSnapshot result = new SnapshotPublisher().Publish(fixture.Layout, fixture.Farm, fixture.Binding);
    Check(result.Record.Files.Count == 4);
    Check(Path.GetFileName(result.Directory) == result.Record.Snapshot && Guid.TryParseExact(result.Record.Snapshot, "D", out _));
    Check(result.Record.Files.Select(file => file.Path).SequenceEqual(new[] { fixture.Farm, "SaveGameInfo", fixture.Farm + "_old", "SaveGameInfo_old" }));
    foreach (SnapshotFile file in result.Record.Files)
    {
        byte[] bytes = File.ReadAllBytes(Path.Combine(result.Directory, file.Path));
        Check(file.Length == bytes.Length && file.Sha256 == Convert.ToHexStringLower(SHA256.HashData(bytes)));
    }
    Check(Directory.GetFiles(result.Directory).Length == 5);
    using var json = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(result.Directory, "ready.json")));
    Check(json.RootElement.GetProperty("schemaVersion").GetInt32() == 1);
    JsonElement first = json.RootElement.GetProperty("files")[0];
    Check(first.TryGetProperty("path", out _) && first.TryGetProperty("length", out _) && first.TryGetProperty("sha256", out _));
    Check(!first.TryGetProperty("name", out _) && !first.TryGetProperty("bytes", out _));
});

Test("two current files and independent optional backup accepted", () =>
{
    using var fixture = new Fixture();
    var publisher = new SnapshotPublisher();
    Check(publisher.Publish(fixture.Layout, fixture.Farm, fixture.Binding).Record.Files.Count == 2);
    File.WriteAllText(Path.Combine(fixture.FarmRoot, fixture.Farm + "_old"), "old");
    Check(publisher.Publish(fixture.Layout, fixture.Farm, fixture.Binding).Record.Files.Count == 3);
});

Test("ready is absent throughout copying and appears only complete", () =>
{
    using var fixture = new Fixture();
    int stages = 0;
    var publisher = new SnapshotPublisher(stage =>
    {
        stages++;
        Check(fixture.ReadyCount == 0);
        if (stage == SnapshotStage.BeforeReady)
            Check(Directory.EnumerateFiles(fixture.Layout.SnapshotsRoot, "ready.json.tmp", SearchOption.AllDirectories).Count() == 1);
    });
    var coordinator = new SaveCoordinator(publisher);
    coordinator.Begin(fixture.Layout, fixture.Binding);
    bool notified = false;
    coordinator.Complete(fixture.Layout, fixture.Farm, snapshot =>
    {
        notified = true;
        Check(File.Exists(Path.Combine(snapshot.Directory, "ready.json")));
        Check(snapshot.Record.Files.All(file => File.Exists(Path.Combine(snapshot.Directory, file.Path))));
        Check(!File.Exists(Path.Combine(snapshot.Directory, "ready.json.tmp")));
    });
    Check(stages == 3 && notified && fixture.ReadyCount == 1);
});

foreach (SnapshotStage mutationStage in new[] { SnapshotStage.AfterInitialHash, SnapshotStage.AfterCopy })
    Test("source mutation rejected at " + mutationStage, () =>
    {
        using var fixture = new Fixture();
        var publisher = new SnapshotPublisher(stage =>
        { if (stage == mutationStage) File.AppendAllText(Path.Combine(fixture.FarmRoot, fixture.Farm), " changed"); });
        Throws<IOException>(() => publisher.Publish(fixture.Layout, fixture.Farm, fixture.Binding));
        Check(fixture.ReadyCount == 0);
    });

Test("backup appearing during copy rejects snapshot", () =>
{
    using var fixture = new Fixture();
    var publisher = new SnapshotPublisher(stage =>
    { if (stage == SnapshotStage.AfterCopy) File.WriteAllText(Path.Combine(fixture.FarmRoot, "SaveGameInfo_old"), "new backup"); });
    Throws<IOException>(() => publisher.Publish(fixture.Layout, fixture.Farm, fixture.Binding));
    Check(fixture.ReadyCount == 0);
});

Test("pre-save binding survives account switch and duplicate events", () =>
{
    using var fixture = new Fixture();
    WriteContext(fixture, fixture.Binding);
    var coordinator = new SaveCoordinator(new SnapshotPublisher());
    coordinator.Begin(fixture.Layout, ContextReader.Read(fixture.Layout.ContextPath));
    var replacement = new AccountBinding(1, "76561198000000002", 42);
    WriteContext(fixture, replacement);
    coordinator.Begin(fixture.Layout, ContextReader.Read(fixture.Layout.ContextPath));
    int notifications = 0;
    PublishedSnapshot first = coordinator.Complete(fixture.Layout, fixture.Farm, _ => notifications++)!;
    Check(first.Record.SteamId == fixture.Binding.SteamId && first.Record.BindingGeneration == fixture.Binding.BindingGeneration);
    Check(coordinator.Complete(fixture.Layout, fixture.Farm, _ => notifications++) is null);
    coordinator.Begin(fixture.Layout, ContextReader.Read(fixture.Layout.ContextPath));
    PublishedSnapshot second = coordinator.Complete(fixture.Layout, fixture.Farm, _ => notifications++)!;
    Check(second.Record.SteamId == replacement.SteamId && second.Record.BindingGeneration == 42);
    Check(notifications == 2);
});

Test("completion without pre-save context never guesses ownership", () =>
{
    using var fixture = new Fixture();
    var coordinator = new SaveCoordinator(new SnapshotPublisher());
    Check(coordinator.Complete(fixture.Layout, fixture.Farm, _ => throw new Exception("Unexpected notify")) is null);
    Check(fixture.ReadyCount == 0);
});

Test("unbound and malformed contexts cannot inherit another account", () =>
{
    using var fixture = new Fixture();
    Check(ContextReader.Read(fixture.Layout.ContextPath) == AccountBinding.Unbound);
    foreach (string json in new[] { "{}", "not json", "{\"schemaVersion\":1,\"steamId\":null,\"bindingGeneration\":1}", "{\"schemaVersion\":2,\"steamId\":\"76561198000000001\",\"bindingGeneration\":1}", "{\"schemaVersion\":1,\"steamId\":\"76561198000000001\",\"bindingGeneration\":-1}" })
    { File.WriteAllText(fixture.Layout.ContextPath, json); Check(ContextReader.Read(fixture.Layout.ContextPath) == AccountBinding.Unbound); }
    WriteContext(fixture, new AccountBinding(1, "unbound", 7));
    var coordinator = new SaveCoordinator(new SnapshotPublisher());
    coordinator.Begin(fixture.Layout, ContextReader.Read(fixture.Layout.ContextPath));
    var ready = coordinator.Complete(fixture.Layout, fixture.Farm, _ => { })!;
    Check(ready.Record.SteamId == "unbound" && ready.Record.BindingGeneration == 7);
});

Test("invalid farm paths and missing required file fail closed", () =>
{
    using var fixture = new Fixture();
    foreach (string farm in new[] { "", ".", "..", "../Farm_1", "folder/Farm_1", "folder\\Farm_1", "C:Farm_1" })
        Throws<InvalidDataException>(() => new SnapshotPublisher().Publish(fixture.Layout, farm, fixture.Binding));
    File.Delete(Path.Combine(fixture.FarmRoot, "SaveGameInfo"));
    Throws<FileNotFoundException>(() => new SnapshotPublisher().Publish(fixture.Layout, fixture.Farm, fixture.Binding));
    Check(fixture.ReadyCount == 0);
});

Test("symlink farm is rejected", () =>
{
    using var fixture = new Fixture();
    string linked = Path.Combine(fixture.Layout.SavesRoot, "Link_1");
    try { Directory.CreateSymbolicLink(linked, fixture.FarmRoot); }
    catch (Exception ex) when (ex is UnauthorizedAccessException or PlatformNotSupportedException or IOException)
    {
        if (!OperatingSystem.IsWindows()) throw new SkipSignal(ex.GetType().Name);
        var start = new ProcessStartInfo("cmd.exe", "/d /c mklink /J \"" + linked + "\" \"" + fixture.FarmRoot + "\"")
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        using var process = Process.Start(start)!;
        process.WaitForExit();
        if (process.ExitCode != 0) throw new SkipSignal("Neither symbolic links nor directory junctions are available.");
    }
    try { Throws<IOException>(() => new SnapshotPublisher().Publish(fixture.Layout, "Link_1", fixture.Binding)); }
    finally { Directory.Delete(linked); }
    Check(fixture.ReadyCount == 0);
});

Test("failed host wake preserves durable readiness and consumes event", () =>
{
    using var fixture = new Fixture();
    var coordinator = new SaveCoordinator(new SnapshotPublisher());
    coordinator.Begin(fixture.Layout, fixture.Binding);
    Throws<IOException>(() => coordinator.Complete(fixture.Layout, fixture.Farm, _ => throw new IOException("wake unavailable")));
    Check(fixture.ReadyCount == 1);
    Check(coordinator.Complete(fixture.Layout, fixture.Farm, _ => throw new Exception("duplicate")) is null);
});

Console.WriteLine($"RESULT: {passed} tests passed; {skipped} platform capability skips.");

static void WriteContext(Fixture fixture, AccountBinding binding) =>
    File.WriteAllBytes(fixture.Layout.ContextPath, JsonSerializer.SerializeToUtf8Bytes(binding, BridgeContract.Json));

sealed class FatalSignal : Exception;
sealed class SkipSignal(string message) : Exception(message);

sealed class Fixture : IDisposable
{
    public string Root { get; } = Path.Combine(Path.GetTempPath(), "Cinderbox-CloudBridge-" + Guid.NewGuid().ToString("N"));
    public string Farm { get; } = "Farm_123456789";
    public SaveLayout Layout { get; }
    public string FarmRoot => Path.Combine(Layout.SavesRoot, Farm);
    public AccountBinding Binding { get; } = new(1, "76561198000000001", 41);
    public int ReadyCount => Directory.Exists(Layout.SnapshotsRoot) ? Directory.EnumerateFiles(Layout.SnapshotsRoot, "ready.json", SearchOption.AllDirectories).Count() : 0;
    public Fixture(bool backups = false)
    {
        string platformRoot = Path.Combine(Root, "desktop");
        Layout = new("desktop", platformRoot, Path.Combine(platformRoot, "SavesCloud"));
        Directory.CreateDirectory(FarmRoot);
        File.WriteAllText(Path.Combine(FarmRoot, Farm), "<SaveGame>test main</SaveGame>");
        File.WriteAllText(Path.Combine(FarmRoot, "SaveGameInfo"), "<Farmer>test info</Farmer>");
        if (backups)
        {
            File.WriteAllText(Path.Combine(FarmRoot, Farm + "_old"), "<SaveGame>old</SaveGame>");
            File.WriteAllText(Path.Combine(FarmRoot, "SaveGameInfo_old"), "<Farmer>old</Farmer>");
        }
    }
    public void Dispose() { if (Directory.Exists(Root)) Directory.Delete(Root, true); }
}
