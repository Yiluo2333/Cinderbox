using System.Text.Json;

namespace Cinderbox.CloudBridge.Core;

public static class ContextReader
{
    public static AccountBinding Read(string path)
    {
        try
        {
            var info = new FileInfo(path);
            if (!info.Exists || info.Length is <= 0 or > 4096 || (info.Attributes & FileAttributes.ReparsePoint) != 0)
                return AccountBinding.Unbound;
            using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            var binding = JsonSerializer.Deserialize<AccountBinding>(file, new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
            if (binding is null || binding.SchemaVersion != 1 || binding.BindingGeneration < 0) return AccountBinding.Unbound;
            if (binding.SteamId == "unbound") return binding;
            if (binding.SteamId is null || binding.SteamId.Length is < 16 or > 20 ||
                binding.SteamId.Any(c => c < '0' || c > '9') || !ulong.TryParse(binding.SteamId, out ulong id) || id == 0)
                return AccountBinding.Unbound;
            return binding;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or NotSupportedException)
        { return AccountBinding.Unbound; }
    }
}
