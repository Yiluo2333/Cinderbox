using System.Security.Cryptography;
using System.Text.Json;

namespace Cinderbox.CloudBridge.Core;

public enum SnapshotStage { AfterInitialHash, AfterCopy, BeforeReady }

public sealed class SnapshotPublisher
{
    private readonly Action<SnapshotStage>? observer;
    public SnapshotPublisher(Action<SnapshotStage>? observer = null) => this.observer = observer;

    public PublishedSnapshot Publish(SaveLayout layout, string farm, AccountBinding binding)
    {
        ValidateFarm(farm);
        RequireDirectory(layout.SavesRoot);
        string source = Path.Combine(layout.SavesRoot, farm);
        RequireDirectory(source);
        List<string> names = StandardFiles(source, farm);
        var initial = names.Select(name => HashFile(source, name)).ToArray();
        observer?.Invoke(SnapshotStage.AfterInitialHash);
        string id = Guid.NewGuid().ToString("D");
        Directory.CreateDirectory(layout.SnapshotsRoot);
        RequireDirectory(layout.SnapshotsRoot);
        string staging = Path.Combine(layout.SnapshotsRoot, "." + id + ".tmp");
        string final = Path.Combine(layout.SnapshotsRoot, id);
        Directory.CreateDirectory(staging);
        bool published = false, moved = false;
        try
        {
            foreach (string name in names)
            {
                RequireFile(Path.Combine(source, name));
                using var input = new FileStream(Path.Combine(source, name), FileMode.Open, FileAccess.Read, FileShare.Read);
                using var output = new FileStream(Path.Combine(staging, name), FileMode.CreateNew, FileAccess.Write, FileShare.None);
                input.CopyTo(output);
                output.Flush(true);
            }
            observer?.Invoke(SnapshotStage.AfterCopy);
            RequireDirectory(layout.SavesRoot);
            RequireDirectory(source);
            if (!names.SequenceEqual(StandardFiles(source, farm))) throw new IOException("Standard save file set changed during snapshot.");
            for (int i = 0; i < names.Count; ++i)
            {
                if (initial[i] != HashFile(staging, names[i]) || initial[i] != HashFile(source, names[i]))
                    throw new IOException("Save content changed during snapshot.");
            }
            var record = new SnapshotRecord(1, id, layout.Platform, farm, DateTimeOffset.UtcNow,
                binding.SteamId, binding.BindingGeneration, initial);
            byte[] json = JsonSerializer.SerializeToUtf8Bytes(record, BridgeContract.Json);
            using (var stream = new FileStream(Path.Combine(staging, "ready.json.tmp"), FileMode.CreateNew, FileAccess.Write, FileShare.None))
            { stream.Write(json); stream.Flush(true); }
            observer?.Invoke(SnapshotStage.BeforeReady);
            Directory.Move(staging, final);
            moved = true;
            File.Move(Path.Combine(final, "ready.json.tmp"), Path.Combine(final, "ready.json"));
            published = true;
            return new(record, final);
        }
        finally
        {
            if (!published)
            {
                try { Directory.Delete(moved ? final : staging, true); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }
    }

    public static void ValidateFarm(string farm)
    {
        if (string.IsNullOrWhiteSpace(farm) || farm.Length > 200 || farm is "." or ".." ||
            farm.IndexOfAny(new[] { '/', (char)92, ':', (char)0 }) >= 0 || farm.Any(char.IsControl) ||
            Path.GetFileName(farm) != farm || farm.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            throw new InvalidDataException("Invalid farm directory name.");
    }

    private static List<string> StandardFiles(string source, string farm)
    {
        var names = new List<string> { farm, "SaveGameInfo" };
        foreach (string name in names) RequireFile(Path.Combine(source, name));
        foreach (string name in new[] { farm + "_old", "SaveGameInfo_old" })
            if (File.Exists(Path.Combine(source, name))) { RequireFile(Path.Combine(source, name)); names.Add(name); }
        return names;
    }

    private static SnapshotFile HashFile(string directory, string name)
    {
        string path = Path.Combine(directory, name);
        RequireFile(path);
        using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        long length = stream.Length;
        string hash = Convert.ToHexStringLower(SHA256.HashData(stream));
        if (stream.Length != length) throw new IOException("Save length changed during hashing.");
        return new(name, length, hash);
    }

    private static void RequireDirectory(string path)
    {
        FileAttributes attributes = File.GetAttributes(path);
        if ((attributes & FileAttributes.Directory) == 0 || (attributes & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Save/snapshot directory must be a real directory.");
    }

    private static void RequireFile(string path)
    {
        FileAttributes attributes = File.GetAttributes(path);
        if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
            throw new IOException("Standard save file must be a regular file.");
    }
}
