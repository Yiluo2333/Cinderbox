using System.Text.Json;

namespace Cinderbox.CloudBridge.Core;

public sealed record PathGateResult(bool Allowed, SaveLayout? Layout, string GameSavesPath, string SmapiSavesPath, string Reason);

public static class PathGate
{
    public static string Normalize(string? path)
    {
        if (string.IsNullOrWhiteSpace(path)) return "";
        string result = path.Replace((char)92, '/').TrimEnd('/');
        const string androidAlias = "/storage/emulated/0";
        if (result == androidAlias || result.StartsWith(androidAlias + "/", StringComparison.Ordinal))
            result = "/sdcard" + result[androidAlias.Length..];
        return result;
    }

    public static PathGateResult Evaluate(string? gameSavesPath, string? smapiSavesPath)
    {
        string game = Normalize(gameSavesPath), smapi = Normalize(smapiSavesPath);
        foreach (string platform in new[] { "desktop", "mobile" })
        {
            string root = "/sdcard/StardewValley/" + platform;
            string expected = root + "/SavesCloud";
            if (game == expected && smapi == expected)
                return new(true, new(platform, root, expected), game, smapi, "isolated");
        }
        return new(false, null, game, smapi, "Both actual save paths must resolve to the same desktop/mobile SavesCloud directory.");
    }

    public static void Enforce(PathGateResult result, string evidencePath, string stage, Action<string> fatal)
    {
        if (result.Allowed) return;
        try
        {
            string? parent = Path.GetDirectoryName(evidencePath);
            if (parent is not null) Directory.CreateDirectory(parent);
            string temp = evidencePath + ".tmp";
            byte[] json = JsonSerializer.SerializeToUtf8Bytes(new
            {
                schemaVersion = 1, state = "blocked", stage, occurredUtc = DateTimeOffset.UtcNow,
                result.GameSavesPath, result.SmapiSavesPath, result.Reason,
                expected = new[] { "/sdcard/StardewValley/desktop/SavesCloud", "/sdcard/StardewValley/mobile/SavesCloud" }
            }, BridgeContract.Json);
            using (var stream = new FileStream(temp, FileMode.Create, FileAccess.Write, FileShare.None))
            { stream.Write(json); stream.Flush(true); }
            File.Move(temp, evidencePath, true);
        }
        catch { /* Evidence is best effort; termination is mandatory even when storage fails. */ }
        fatal(BridgeContract.FatalPathMessage);
        throw new InvalidOperationException(BridgeContract.FatalPathMessage);
    }
}
