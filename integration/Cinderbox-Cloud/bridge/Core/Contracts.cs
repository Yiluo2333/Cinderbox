using System.Text.Json;

namespace Cinderbox.CloudBridge.Core;

public static class BridgeContract
{
    public const string PackageName = "com.sync.cinderbox";
    public const string Action = "com.sync.cinderbox.SNAPSHOT_READY";
    public const string Receiver = "com.sync.cinderbox.cloud.CloudWakeReceiver";
    public const string FatalPathMessage = "Cinderbox Cloud save-path mismatch";
    public static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true };
    public static bool IsEnabled(string? packageName) => string.Equals(packageName, PackageName, StringComparison.Ordinal);
}

public sealed record AccountBinding(int SchemaVersion, string SteamId, long BindingGeneration)
{
    public static AccountBinding Unbound { get; } = new(1, "unbound", 0);
}

public sealed record SnapshotFile(string Path, long Length, string Sha256);
public sealed record SnapshotRecord(int SchemaVersion, string Snapshot, string Platform, string Farm,
    DateTimeOffset CreatedUtc, string SteamId, long BindingGeneration, IReadOnlyList<SnapshotFile> Files);
public sealed record PublishedSnapshot(SnapshotRecord Record, string Directory);
public sealed record SaveLayout(string Platform, string PlatformRoot, string SavesRoot)
{
    public string SnapshotsRoot => System.IO.Path.Combine(PlatformRoot, "CloudSnapshots");
    public string ContextPath => System.IO.Path.Combine(PlatformRoot, "CloudContext.json");
}
