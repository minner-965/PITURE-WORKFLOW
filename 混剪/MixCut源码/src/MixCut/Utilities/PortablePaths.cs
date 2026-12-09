using System.IO;
using System.Text.Json;

namespace MixCut.Utilities;

internal static class PortablePaths
{
    internal static string SettingsFile => Environment.GetEnvironmentVariable("MIXCUT_PATHS_FILE")
        ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MixCut", "paths.json");

    internal static string? Get(string key)
    {
        if (!File.Exists(SettingsFile)) return null;
        using var json = JsonDocument.Parse(File.ReadAllText(SettingsFile));
        if (json.RootElement.ValueKind != JsonValueKind.Object) throw new InvalidDataException("Invalid MixCut paths configuration");
        if (!json.RootElement.TryGetProperty(key, out var value)) return null;
        if (value.ValueKind != JsonValueKind.String) throw new InvalidDataException($"Invalid path: {key}");
        return value.GetString();
    }
    internal static string Workspace => Environment.GetEnvironmentVariable("MIXCUT_MATRIX_WORKSPACE")
        ?? Get("workspace") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "MixCut", "workspace");
}
