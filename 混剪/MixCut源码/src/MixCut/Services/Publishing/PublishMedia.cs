using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Data.Sqlite;
using MixCut.Services.Content;

namespace MixCut.Services.Publishing;

public sealed record PublishMedia(string File, string BatchKey = "", string Title = "", string Tags = "", string ExpectedSha = "",
    string ContentType = "", string Description = "", string PublishTextHash = "", string SourceApprovalId = "", string CopyIssue = "");
public sealed record DeliveredBatch(string Name, List<PublishMedia> Films)
{
    public override string ToString() => $"{Name}（{Films.Count} 条）";
}

public static class PublishSources
{
    public static List<PublishMedia> FromFolder(string path, string batchKey) =>
        Directory.EnumerateFiles(path).Where(f => Path.GetExtension(f).Equals(".mp4", StringComparison.OrdinalIgnoreCase))
            .Order(StringComparer.OrdinalIgnoreCase).Select(f => new PublishMedia(f, batchKey.Trim())).ToList();

    public static List<PublishMedia> FromPath(string path, string batchKey)
    {
        if (!File.Exists(path)) return FromFolder(path, batchKey);
        var file = Path.GetFullPath(path);
        var workspace = ReferenceMedia.Workspace();
        var known = workspace == null ? null : FromOutboxes(workspace)
            .FirstOrDefault(m => string.Equals(m.File, file, StringComparison.OrdinalIgnoreCase));
        var result = known ?? new PublishMedia(file);
        return [string.IsNullOrWhiteSpace(batchKey) ? result : result with { BatchKey = batchKey.Trim() }];
    }

    private static readonly (string Channel, string Directory)[] Outboxes =
        [("factory", "01-工厂混剪"), ("article", "02-公众号科普")];

    internal static List<PublishMedia> FromOutboxes(string root)
    {
        root = Path.GetFullPath(root);
        var catalog = new Dictionary<string, PublishMedia>(StringComparer.OrdinalIgnoreCase);
        string ledger = Path.Combine(root, "矩阵制片", "交付记录.sqlite3");
        if (File.Exists(ledger))
        {
            using var db = OpenReadOnly(ledger);
            using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT channel,id,name,sha FROM films WHERE channel IN ('factory','article')";
            using var rows = cmd.ExecuteReader();
            while (rows.Read())
            {
                var channel = rows.GetString(0);
                var id = rows.GetString(1);
                var name = rows.GetString(2);
                if (Path.GetFileName(name) != name) continue;
                string folder = Outboxes.First(o => o.Channel == channel).Directory;
                string path = Path.Combine(root, "矩阵成片", folder, name);
                string title = OutboxTitle(name, channel, id);
                catalog[path] = new PublishMedia(path, channel + "/" + id, title, ExpectedSha: rows.GetString(3));
            }
            if (catalog.Values.Any(m => m.BatchKey.StartsWith("factory/content:", StringComparison.Ordinal)))
                foreach (var film in Delivered(root).SelectMany(b => b.Films))
                    catalog[film.File] = film;
        }
        var result = new List<PublishMedia>();
        foreach (var (channel, subdir) in Outboxes)
        {
            string folder = Path.Combine(root, "矩阵成片", subdir);
            if (!Directory.Exists(folder)) continue;
            foreach (var item in FromFolder(folder, ""))
            {
                var media = catalog.GetValueOrDefault(item.File) ?? item with { Title = OutboxTitle(item.File, channel, "") };
                result.Add(media with { ContentType = channel });
            }
        }
        return result;
    }

    private static string OutboxTitle(string name, string channel, string id)
    {
        string title = Path.GetFileNameWithoutExtension(name);
        if (id.StartsWith("单篇/", StringComparison.Ordinal))
        {
            string prefix = id[3..].Replace('/', '-') + "-";
            if (title.StartsWith(prefix, StringComparison.Ordinal)) return title[prefix.Length..];
        }
        return Regex.Replace(title, channel == "article"
            ? @"^\d{3}-.+?-\d{3}-\d{4}-\d{2}-\d{2}-"
            : @"^\d{2,3}-", "");
    }

    internal static async Task<string> HashAsync(string path, CancellationToken token)
    {
        await using var stream = File.OpenRead(path);
        return Convert.ToHexString(await SHA256.HashDataAsync(stream, token)).ToLowerInvariant();
    }

    public static List<DeliveredBatch> Delivered() => Delivered(ReferenceMedia.Workspace());

    internal static List<DeliveredBatch> Delivered(string? root, string? contentData = null)
    {
        if (root == null) return [];
        string ledger = Path.Combine(root, "矩阵制片", "交付记录.sqlite3");
        if (!File.Exists(ledger)) return [];
        using var db = OpenReadOnly(ledger);
        using var cmd = db.CreateCommand();
        cmd.CommandText = "SELECT id,name,sha FROM films WHERE channel='factory' AND id LIKE 'content:%' ORDER BY id";
        using var rows = cmd.ExecuteReader();
        var batches = new Dictionary<string, DeliveredBatch>();
        string data = contentData ?? Environment.GetEnvironmentVariable("MIXCUT_CONTENT_DATA") ?? Path.Combine(root, "矩阵制片", "内容生产数据");
        string dbFile = Path.Combine(data, "content.sqlite3");
        using var content = File.Exists(dbFile) ? OpenReadOnly(dbFile) : null;
        bool hasScriptBatches = false;
        if (content != null)
        {
            using var table = content.CreateCommand();
            table.CommandText = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='script_batches'";
            hasScriptBatches = table.ExecuteScalar() != null;
        }
        while (rows.Read())
        {
            string[] key = rows.GetString(0).Split(':');
            if (key.Length != 3 || !int.TryParse(key[2], out var index)) continue;
            string name = Path.GetFileName(rows.GetString(1));
            string file = Path.Combine(root, "矩阵成片", "01-工厂混剪", name);
            string title = "", tags = "", batchKey = key[1], label = key[1];
            if (content != null)
            {
                bool foundNewBatch = false;
                if (hasScriptBatches)
                {
                    using var current = content.CreateCommand();
                    current.CommandText = "SELECT data FROM script_batches WHERE id=$id";
                    current.Parameters.AddWithValue("$id", key[1]);
                    if (current.ExecuteScalar() is string dataJson)
                    {
                        foundNewBatch = true;
                        using var json = JsonDocument.Parse(dataJson);
                        var batchData = json.RootElement;
                        if (batchData.TryGetProperty("name", out var batchName) && batchName.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(batchName.GetString()))
                            label = batchName.GetString()!;
                        if (batchData.TryGetProperty("items", out var items) && items.ValueKind == JsonValueKind.Array && index >= 0 && index < items.GetArrayLength())
                        {
                            var item = items[index];
                            if (item.TryGetProperty("title", out var t) && t.ValueKind == JsonValueKind.String) title = t.GetString() ?? "";
                            if (item.TryGetProperty("tags", out var words) && words.ValueKind == JsonValueKind.Array)
                                tags = string.Join(",", words.EnumerateArray().Where(w => w.ValueKind == JsonValueKind.String).Select(w => w.GetString()));
                        }
                    }
                }
                if (!foundNewBatch)
                {
                using var query = content.CreateCommand();
                query.CommandText = "SELECT id,json_extract(data,'$.template.name'),json_extract(data,'$.batch.rows') FROM refs WHERE json_extract(data,'$.batch.id')=$id";
                query.Parameters.AddWithValue("$id", key[1]);
                using var r = query.ExecuteReader();
                if (r.Read() && !r.IsDBNull(2))
                {
                    batchKey = r.GetString(0);
                    if (!r.IsDBNull(1)) label = r.GetString(1) + " · " + key[1];
                    using var json = JsonDocument.Parse(r.GetString(2));
                    if (index >= 0 && index < json.RootElement.GetArrayLength())
                    {
                        var row = json.RootElement[index];
                        if (row.TryGetProperty("title", out var t)) title = t.GetString() ?? "";
                        if (row.TryGetProperty("tags", out var words)) tags = string.Join(",", words.EnumerateArray().Select(w => w.GetString()));
                    }
                }
                }
            }
            if (!batches.TryGetValue(key[1], out var batch)) batches[key[1]] = batch = new(label, []);
            batch.Films.Add(new(file, batchKey, title, tags, rows.GetString(2)));
        }
        return batches.Values.ToList();
    }

    private static SqliteConnection OpenReadOnly(string file)
    {
        var c = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = file, Mode = SqliteOpenMode.ReadOnly }.ToString());
        c.Open(); return c;
    }
}
