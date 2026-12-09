using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using Microsoft.Data.Sqlite;

namespace MixCut.Services.Publishing;

internal static class InboxPublishingCopy
{
    public static async Task RequireCurrentFactoryVoiceAsync(PublishTask task, CancellationToken token)
    {
        var root = MixCut.Services.Content.ReferenceMedia.Workspace();
        bool factory = task.ContentType == "factory" || task.BatchKey.StartsWith("factory/", StringComparison.OrdinalIgnoreCase)
            || task.VideoPath.Split(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar).Contains("01-工厂混剪", StringComparer.OrdinalIgnoreCase);
        var sidecar = task.VideoPath + ".publish.json";
        if (!task.AutoImported && !factory && File.Exists(sidecar))
        {
            using var info = JsonDocument.Parse(await File.ReadAllTextAsync(sidecar, token));
            factory = info.RootElement.TryGetProperty("channel", out var channel) && channel.GetString() == "factory";
        }
        if (!task.AutoImported && !factory && root != null) factory = KnownFactoryFilm(root, task.VideoSha256);
        if (!factory) return;
        if (root == null) throw new InvalidOperationException("无法定位工厂音色登记，成片需重做并重新核验。");
        var copy = await LoadAsync(root, new(task.VideoPath, task.BatchKey, task.Title, task.Tags,
            task.VideoSha256, "factory"), true, token);
        if (copy.CopyIssue.Length > 0) throw new InvalidOperationException(copy.CopyIssue);
    }
    private static bool KnownFactoryFilm(string root, string sha)
    {
        if (sha.Length != 64) return false;
        var path = Path.Combine(root, "矩阵制片", "内容生产数据", "content.sqlite3");
        if (!File.Exists(path)) return false;
        using var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = path, Mode = SqliteOpenMode.ReadOnly }.ToString());
        db.Open();
        using var query = db.CreateCommand();
        query.CommandText = "SELECT data FROM script_batches UNION ALL SELECT data FROM refs";
        using var rows = query.ExecuteReader();
        while (rows.Read())
        {
            using var data = JsonDocument.Parse(rows.GetString(0));
            var obj = data.RootElement;
            if (obj.TryGetProperty("items", out var items) && items.ValueKind == JsonValueKind.Array)
                foreach (var item in items.EnumerateArray())
                    if (item.TryGetProperty("film", out var film) && film.ValueKind == JsonValueKind.Object &&
                        film.TryGetProperty("sha256", out var found) && string.Equals(found.GetString(), sha, StringComparison.OrdinalIgnoreCase)) return true;
            if (obj.TryGetProperty("v2", out var v2) && v2.ValueKind == JsonValueKind.Object && v2.TryGetProperty("variants", out var variants) && variants.ValueKind == JsonValueKind.Array)
                foreach (var variant in variants.EnumerateArray())
                    if (variant.TryGetProperty("last_render", out var film) && film.ValueKind == JsonValueKind.Object &&
                        film.TryGetProperty("sha256", out var found) && string.Equals(found.GetString(), sha, StringComparison.OrdinalIgnoreCase)) return true;
        }
        return false;
    }
    public static async Task<PublishMedia> LoadAsync(string workspace, PublishMedia media, bool checkOnly, CancellationToken token)
    {
        var python = Path.Combine(workspace, "WechatVideo", "_kit", "runtime", "python", "python.exe");
        var entry = Path.Combine(workspace, "矩阵制片", "content", "inbox_copy.py");
        if (!File.Exists(python) || !File.Exists(entry))
            return media with { CopyIssue = "未找到工作区的发布资料核验入口。" };
        var start = new ProcessStartInfo(python) {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
        foreach (var arg in new[] { "-B", "-X", "utf8", entry, media.File, media.ExpectedSha, media.ContentType }) start.ArgumentList.Add(arg);
        if (checkOnly) start.ArgumentList.Add("--check-only");
        using var process = Process.Start(start) ?? throw new IOException("无法启动发布资料核验。");
        using var cancel = token.Register(() => { try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { } });
        var stdout = process.StandardOutput.ReadToEndAsync(token);
        var stderr = process.StandardError.ReadToEndAsync(token);
        await process.WaitForExitAsync(token);
        if (process.ExitCode != 0) return media with { CopyIssue = (await stderr).Trim() };
        using var result = JsonDocument.Parse(await stdout);
        var doc = result.RootElement;
        var text = doc.GetProperty("publish_text");
        return media with { Title = text.GetProperty("title").GetString()!, Description = text.GetProperty("description").GetString()!,
            Tags = string.Join(",", text.GetProperty("hashtags").EnumerateArray().Select(w => w.GetString())),
            PublishTextHash = text.GetProperty("sha256").GetString()!, SourceApprovalId = doc.GetProperty("approval_id").GetString() ?? "", CopyIssue = "" };
    }

    // Limits of the title fields used by the pinned native platform uploaders.
    public static string TitleForPlatform(string title, string platform, string description = "", string tags = "")
    {
        int limit = platform switch { "douyin" => 30, "xiaohongshu" => 20, "channels" => 15, _ => throw new ArgumentException("未知发布平台") };
        static string Field(string value, int length, bool restricted) =>
            string.Concat(value.EnumerateRunes().Where(r => !restricted || Rune.IsLetterOrDigit(r) || "《》“”:+?%°".Contains(r.ToString()))
                .Take(length).Select(r => r.ToString()));
        var result = Field(title, limit, platform == "channels");
        if (platform != "channels" || result.EnumerateRunes().Count() >= 7) return result;
        // The uploader accepts 7–15 characters. Prefer a complete reviewed sentence or topic for a short title.
        foreach (var phrase in description.Split(new[] { '。', '！', '？', '\n' }).Concat(tags.Split(',')))
        {
            var candidate = Field(phrase, limit, true);
            if (candidate.EnumerateRunes().Count() >= 7) return candidate;
        }
        return Field(title + description + tags, limit, true);
    }
}
