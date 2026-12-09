using System.IO;
using System.Security.Cryptography;
using System.Collections.Concurrent;
using System.Text.Json;
using Microsoft.Data.Sqlite;

namespace MixCut.Services.Content;

/// <summary>The ordinary editor also excludes media registered in the matrix reference library.</summary>
internal static class ReferenceMedia
{
    internal static string? Workspace()
    {
        if (Environment.GetEnvironmentVariable("MIXCUT_MATRIX_WORKSPACE") is { Length: > 0 } root) return root;
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); dir != null; dir = dir.Parent)
            if (File.Exists(Path.Combine(dir.FullName, "矩阵制片", "content", "studio.py"))) return dir.FullName;
        return null;
    }

    internal static string DataDirectory()
    {
        var data = Environment.GetEnvironmentVariable("MIXCUT_CONTENT_DATA");
        if (!string.IsNullOrWhiteSpace(data)) return data;
        return Workspace() is {} root ? Path.Combine(root, "矩阵制片", "内容生产数据")
                                      : Path.Combine(Utilities.AppPaths.Root, "内容生产数据");
    }

    private static SqliteConnection? Open()
    {
        var file = Path.Combine(DataDirectory(), "content.sqlite3");
        if (!File.Exists(file)) return null;
        var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = file, Mode = SqliteOpenMode.ReadOnly }.ToString());
        db.Open();
        return db;
    }

    private static readonly ConcurrentDictionary<(string Path, bool Full), (long Length, long Stamp, string Hash)> FileHashes = new();

    private static string? CachedHash(string path, bool full)
    {
        var file = new FileInfo(path);
        if (!file.Exists) return null;
        long length = file.Length, stamp = file.LastWriteTimeUtc.Ticks;
        var key = (file.FullName, full);
        if (FileHashes.TryGetValue(key, out var entry) && entry.Length == length && entry.Stamp == stamp) return entry.Hash;
        string? hash;
        if (full)
        {
            using var stream = file.OpenRead();
            hash = Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
        }
        else hash = ViewModels.ImportViewModel.ComputeFileHash(file.FullName);
        if (hash != null) FileHashes[key] = (length, stamp, hash);
        return hash;
    }

    internal static Guid[] NativeVideoIds(string? nativeFile = null)
    {
        using var db = Open();
        if (db == null) return [];
        using var cmd = db.CreateCommand();
        cmd.CommandText = "SELECT j.value FROM refs r, json_each(r.data,'$.native_ids') j";
        var result = new HashSet<Guid>();
        using (var reader = cmd.ExecuteReader())
            while (reader.Read()) if (Guid.TryParse(reader.GetString(0), out var id)) result.Add(id);
        if (!File.Exists(nativeFile)) return result.ToArray();
        var byQuickHash = new Dictionary<string, HashSet<string>>();
        cmd.CommandText = "SELECT id,json_extract(data,'$.path') FROM refs";
        using (var reader = cmd.ExecuteReader())
            while (reader.Read())
            {
                if (reader.IsDBNull(1) || CachedHash(reader.GetString(1), false) is not {} quick) continue;
                if (!byQuickHash.TryGetValue(quick, out var hashes)) byQuickHash[quick] = hashes = new();
                hashes.Add(reader.GetString(0));
            }
        if (byQuickHash.Count == 0) return result.ToArray();
        // Also covers projects opened after a library move or a concurrent ordinary import.
        using var native = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = nativeFile, Mode = SqliteOpenMode.ReadOnly }.ToString());
        native.Open();
        using var query = native.CreateCommand();
        query.CommandText = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='Videos'";
        if (query.ExecuteScalar() == null) return result.ToArray();
        query.CommandText = "SELECT Id,LocalPath,ContentHash FROM Videos WHERE ContentHash IN (SELECT value FROM json_each($hashes))";
        query.Parameters.AddWithValue("$hashes", JsonSerializer.Serialize(byQuickHash.Keys));
        using var candidates = query.ExecuteReader();
        while (candidates.Read())
            if (Guid.TryParse(candidates.GetString(0), out var id) && !result.Contains(id)
                && CachedHash(candidates.GetString(1), true) is {} digest && byQuickHash[candidates.GetString(2)].Contains(digest))
                result.Add(id);
        return result.ToArray();
    }

    internal static void CheckFiles(IEnumerable<string> paths)
    {
        var excluded = FindReferences(paths);
        if (excluded.Count > 0)
            throw new InvalidOperationException("对标原片仅用于结构分析，请选择自有素材：" + Path.GetFileName(excluded.First()));
    }

    internal static HashSet<string> FindReferences(IEnumerable<string> paths)
    {
        var excluded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        using var db = Open();
        if (db == null) return excluded;
        using var cmd = db.CreateCommand();
        cmd.CommandText = "SELECT id,json_extract(data,'$.bytes'),json_extract(data,'$.path') FROM refs";
        using var reader = cmd.ExecuteReader();
        var lookup = new Dictionary<long, HashSet<string>>();
        while (reader.Read())
        {
            long size;
            if (!reader.IsDBNull(1)) size = reader.GetInt64(1);
            else if (File.Exists(reader.GetString(2))) size = new FileInfo(reader.GetString(2)).Length;
            else continue;
            if (!lookup.TryGetValue(size, out var hashes)) lookup[size] = hashes = new(StringComparer.OrdinalIgnoreCase);
            hashes.Add(reader.GetString(0));
        }
        foreach (var path in paths.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            var file = new FileInfo(path);
            if (!file.Exists || !lookup.TryGetValue(file.Length, out var hashes)) continue;
            using var stream = file.OpenRead();
            if (hashes.Contains(Convert.ToHexString(SHA256.HashData(stream))))
                excluded.Add(path);
        }
        return excluded;
    }
}
