using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Content;
using Serilog;

namespace MixCut.Services.Publishing;

public sealed class PublishInbox(IDbContextFactory<PublishingDb> factory, PublishQueue queue)
{
    private sealed record Observation(long Bytes, long Written, string Expected, string Sha = "");
    private readonly Dictionary<string, Observation> _files = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, Observation> _extraFiles = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, (string Sha, long Stamp, DateTime RetryAt, PublishMedia Value)> _copies = new(StringComparer.OrdinalIgnoreCase);

    public string Status { get; private set; } = "正在检查成片目录…";

    public async Task<int> ExcludeListedPathsAsync(string manifest, string workspace, bool retireExtraDrafts = false, CancellationToken token = default)
    {
        using var doc = JsonDocument.Parse(await File.ReadAllTextAsync(manifest, token));
        var folders = new Dictionary<string, string> { ["科普"] = "02-公众号科普", ["混剪"] = "01-工厂混剪" };
        var paths = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var row in doc.RootElement.GetProperty("视频").EnumerateArray())
        {
            string path = Path.GetFullPath(row.GetProperty("文件").GetString()!);
            string sha = row.GetProperty("sha256").GetString()!.ToLowerInvariant();
            var kind = row.GetProperty("类型").GetString()!;
            if (!folders.TryGetValue(kind, out var subdir) || sha.Length != 64 || !sha.All(Uri.IsHexDigit) ||
                !string.Equals(Path.GetDirectoryName(path), Path.GetFullPath(Path.Combine(workspace, "矩阵成片", subdir)), StringComparison.OrdinalIgnoreCase) ||
                !paths.TryAdd(path, sha))
                throw new InvalidDataException("清单的类型、路径或视频指纹无效：" + path);
        }
        if (paths.Count == 0) throw new InvalidDataException("旧片清单中没有视频。");
        await using var db = await factory.CreateDbContextAsync(token);
        await using var transaction = await db.Database.BeginTransactionAsync(token);
        var existing = (await db.InboxBaseline.AsNoTracking().ToListAsync(token))
            .Select(f => (f.VideoPath.ToUpperInvariant(), f.VideoSha256)).ToHashSet();
        void Add(string path, string sha)
        {
            if (existing.Add((path.ToUpperInvariant(), sha))) db.InboxBaseline.Add(new() { VideoPath = path, VideoSha256 = sha });
        }
        foreach (var entry in paths) { Add(entry.Key, "*"); Add(entry.Key, entry.Value); }
        var prefs = await db.Preferences.SingleAsync(token);
        if (retireExtraDrafts && prefs.ExtraInboxIsTest && !string.IsNullOrWhiteSpace(prefs.ExtraInboxPath))
        {
            string extra = Path.GetFullPath(prefs.ExtraInboxPath).TrimEnd(Path.DirectorySeparatorChar);
            var tests = await db.Tasks.Where(t => t.Status == "draft" && t.IsTest && t.AccountId == prefs.ExtraInboxAccountId)
                .Select(t => new { t.VideoPath, t.VideoSha256 }).ToListAsync(token);
            foreach (var t in tests.Where(t => string.Equals(Path.GetDirectoryName(Path.GetFullPath(t.VideoPath)), extra, StringComparison.OrdinalIgnoreCase)))
                Add(Path.GetFullPath(t.VideoPath), t.VideoSha256.ToLowerInvariant());
        }
        prefs.InboxInitialized = true;
        await db.SaveChangesAsync(token);
        await transaction.CommitAsync(token);
        return paths.Count;
    }

    internal static async Task<HashSet<(string Path, string Sha)>> ReadBaselineAsync(PublishingDb db, CancellationToken token)
    {
        var rows = await db.InboxBaseline.AsNoTracking().Select(b => new { b.VideoPath, b.VideoSha256 }).ToListAsync(token);
        return rows.Select(b => (Path.GetFullPath(b.VideoPath).ToUpperInvariant(), b.VideoSha256.ToLowerInvariant())).ToHashSet();
    }

    internal static bool IsExcluded(HashSet<(string Path, string Sha)> baseline, string file, string sha)
    {
        var key = Path.GetFullPath(file).ToUpperInvariant();
        return baseline.Contains((key, "*")) || baseline.Contains((key, sha.ToLowerInvariant()));
    }

    internal bool ScanFailed(string reason)
    {
        var message = "成片目录检查失败：" + reason;
        if (Status == message) return false;
        Status = message;
        return true;
    }

    public async Task SetEnabledAsync(bool enabled)
    {
        await using var db = await factory.CreateDbContextAsync();
        await db.Preferences.ExecuteUpdateAsync(u => u.SetProperty(p => p.AutoImportEnabled, enabled));
    }

    public async Task SetPlatformsAsync(IEnumerable<string> platforms)
    {
        var selected = string.Join(",", platforms.Select(PublishPlatforms.Parse).Distinct(StringComparer.Ordinal));
        if (selected.Length == 0) throw new ArgumentException("请至少选择一个目录接收平台，或关闭自动导入。");
        await using var db = await factory.CreateDbContextAsync();
        await db.Preferences.ExecuteUpdateAsync(u => u.SetProperty(p => p.AutoImportPlatforms, selected));
    }

    public async Task ConfigureExtraAsync(string path, string platform, Guid accountId, bool isTest)
    {
        string full = Path.GetFullPath(path);
        if (!Directory.Exists(full)) throw new DirectoryNotFoundException(full);
        platform = PublishPlatforms.Parse(platform);
        await using var db = await factory.CreateDbContextAsync();
        if (!await db.Accounts.AnyAsync(a => a.Id == accountId && a.Platform == platform)) throw new ArgumentException("指定账号与平台不匹配。");
        var prefs = await db.Preferences.SingleAsync();
        prefs.ExtraInboxPath = full; prefs.ExtraInboxPlatform = platform; prefs.ExtraInboxAccountId = accountId; prefs.ExtraInboxIsTest = isTest;
        await db.SaveChangesAsync();
    }

    public async Task<int> ScanExtraAsync(CancellationToken token = default)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var prefs = await db.Preferences.AsNoTracking().SingleAsync(token);
        if (string.IsNullOrWhiteSpace(prefs.ExtraInboxPath) || prefs.ExtraInboxAccountId is not Guid account || !Directory.Exists(prefs.ExtraInboxPath)) return 0;
        int added = 0;
        var baseline = await ReadBaselineAsync(db, token);
        var delivered = PublishSources.Delivered().SelectMany(b => b.Films).ToList();
        foreach (var file in Directory.EnumerateFiles(prefs.ExtraInboxPath, "*.mp4", SearchOption.TopDirectoryOnly))
        {
            try
            {
            var media = new PublishMedia(file);
            var sha = await ReadFinishedHashAsync(media, false, token, extra: true);
            if (sha == null) continue;
            if (IsExcluded(baseline, file, sha)) continue;
            var matches = delivered.Where(m => string.Equals(m.ExpectedSha, sha, StringComparison.OrdinalIgnoreCase) && string.Equals(Path.GetFileName(m.File), Path.GetFileName(file), StringComparison.OrdinalIgnoreCase)).ToList();
            if (matches.Count > 1 && matches.Select(m => (m.BatchKey, m.Title, m.Tags)).Distinct().Count() > 1) throw new InvalidDataException("交付账本中有多个不同的同名同 SHA 条目，无法确定元数据。");
            media = matches.FirstOrDefault() is { } known ? known with { File = file, ExpectedSha = sha } : media with { ExpectedSha = sha };
            var result = await queue.ImportInboxFileAsync(media, prefs.ExtraInboxPlatform, account, prefs.ExtraInboxIsTest, token);
            added += result.Added;
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            { Log.Debug(ex, "Cannot import extra inbox file {Film}", file); }
        }
        return added;
    }

    public async Task<int> RecordExtraOriginsAsync(IEnumerable<Guid> ids, CancellationToken token = default)
    {
        var requested = ids.Distinct().ToArray();
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        var prefs = await db.Preferences.AsNoTracking().SingleAsync(token);
        var tasks = await db.Tasks.Where(t => requested.Contains(t.Id)).ToListAsync(token);
        if (tasks.Count != requested.Length || requested.Length == 0 || prefs.ExtraInboxAccountId == null) throw new InvalidOperationException("任务或指定目录配置不存在。");
        var delivered = PublishSources.Delivered().SelectMany(b => b.Films).ToList();
        foreach (var task in tasks)
        {
            if (task.Status != "draft" || task.Platform != prefs.ExtraInboxPlatform || task.AccountId != prefs.ExtraInboxAccountId ||
                !string.Equals(Path.GetDirectoryName(Path.GetFullPath(task.VideoPath)), Path.GetFullPath(prefs.ExtraInboxPath).TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(await PublishSources.HashAsync(task.VideoPath, token), task.VideoSha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("任务与指定目录、账号或视频 SHA 不符。");
            if (!delivered.Any(m => string.Equals(Path.GetFileName(m.File), Path.GetFileName(task.VideoPath), StringComparison.OrdinalIgnoreCase) &&
                string.Equals(m.ExpectedSha, task.VideoSha256, StringComparison.OrdinalIgnoreCase) && m.BatchKey == task.BatchKey && m.Title == task.Title && m.Tags == task.Tags))
                throw new InvalidOperationException("任务与正式交付账本元数据不符。");
            task.InboxOrigin = "指定目录自动收件";
        }
        await db.SaveChangesAsync(token); await tx.CommitAsync(token); return tasks.Count;
    }

    internal async Task<bool> ScanAsync(DateTime now, CancellationToken token)
    {
        int added = await ScanExtraAsync(token);
        return await ScanAsync(ReferenceMedia.Workspace(), now, token) || added > 0;
    }

    internal async Task<bool> ScanAsync(string? root, DateTime now, CancellationToken token)
    {
        string oldStatus = Status;
        await using var db = await factory.CreateDbContextAsync(token);
        var prefs = await db.Preferences.AsNoTracking().SingleAsync(token);
        if (!prefs.AutoImportEnabled || root == null)
        {
            Status = prefs.AutoImportEnabled ? "未找到矩阵工作区，等待成片目录。" : "目录自动导入已暂停。";
            return Status != oldStatus;
        }

        string declared = Path.Combine(root, "矩阵制片", "不再发布的旧视频-20261202.json");
        if (!prefs.InboxInitialized && File.Exists(declared))
        {
            await ExcludeListedPathsAsync(declared, root, token: token);
            prefs.InboxInitialized = true;
        }
        var baseline = await ReadBaselineAsync(db, token);
        var entries = (await Task.Run(() => PublishSources.FromOutboxes(root), token)).Where(m => !IsExcluded(baseline, m.File, "")).ToList();
        var present = entries.Select(m => m.File).ToHashSet(StringComparer.OrdinalIgnoreCase);
        foreach (var name in _files.Keys.Where(name => !present.Contains(name)).ToList()) _files.Remove(name);

        var available = new List<PublishMedia>();
        string? issue = null;
        foreach (var media in entries)
        {
            token.ThrowIfCancellationRequested();
            try
            {
                var sha = await ReadFinishedHashAsync(media, !prefs.InboxInitialized, token);
                if (sha != null) available.Add(media with { ExpectedSha = sha });
            }
            catch (Exception ex) when (ex is UnauthorizedAccessException or InvalidDataException)
            {
                issue = Path.GetFileName(media.File) + "：" + ex.Message;
            }
            catch (IOException)
            {
                // A writer may still hold the final name or be replacing the file.
            }
        }
        if (!prefs.InboxInitialized)
            await BaselineAsync(available, token);

        if (!prefs.InboxInitialized) baseline = await ReadBaselineAsync(db, token);
        var selected = prefs.AutoImportPlatforms.Split(',');
        var targets = await db.Accounts.Where(a => selected.Contains(a.Platform)).Select(a => a.Platform).Distinct().ToListAsync(token);
        var registered = await db.Tasks.AsNoTracking().Select(t => new { t.Platform, t.VideoSha256, t.Status, t.AutoImported })
            .ToListAsync(token);
        var occupied = registered.Select(t => (t.Platform, t.VideoSha256.ToLowerInvariant())).ToHashSet();
        var protectedFiles = registered.Where(t => t.Status is "published" or "publishing" or "submitted_pending" or "verification_pending")
            .Select(t => t.VideoSha256).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var unattendedFiles = registered.Where(t => t.AutoImported && (t.Status is "draft" or "confirmed"))
            .Select(t => t.VideoSha256).ToHashSet(StringComparer.OrdinalIgnoreCase);
        int added = 0;
        foreach (var film in available)
        {
            if (IsExcluded(baseline, film.File, film.ExpectedSha)) continue;
            bool preserveCopy = protectedFiles.Contains(film.ExpectedSha);
            var missing = targets.Where(platform => !occupied.Contains((platform, film.ExpectedSha))).ToList();
            if (missing.Count == 0 && (preserveCopy || !unattendedFiles.Contains(film.ExpectedSha))) continue;
            try
            {
                string sidecar = film.File + ".publish.json";
                var stamp = File.Exists(sidecar) ? File.GetLastWriteTimeUtc(sidecar).Ticks : 0;
                bool refresh = !_copies.TryGetValue(film.File, out var previous) || previous.Sha != film.ExpectedSha ||
                    previous.Stamp != stamp || previous.Value.CopyIssue.Length > 0 && now >= previous.RetryAt;
                if (missing.Count == 0 && !refresh) continue;
                var prepared = refresh ? await InboxPublishingCopy.LoadAsync(root, film, preserveCopy, token) : previous.Value;
                if (refresh)
                {
                    _copies[film.File] = (film.ExpectedSha, File.Exists(sidecar) ? File.GetLastWriteTimeUtc(sidecar).Ticks : 0, now.AddMinutes(2), prepared);
                    if (!preserveCopy) await queue.RefreshInboxCopyAsync(prepared, token);
                }
                if (prepared.CopyIssue.Length > 0) issue = Path.GetFileName(film.File) + "：" + prepared.CopyIssue;
                if (missing.Count == 0) continue;
                var imported = await queue.ImportOutboxFileAsync(prepared, missing, token);
                added += imported.Added;
                foreach (string platform in missing) occupied.Add((platform, film.ExpectedSha));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or InvalidOperationException)
            {
                issue = Path.GetFileName(film.File) + "：" + ex.GetBaseException().Message;
                Log.Debug(ex, "Cannot import outbox file {Film}", film.File);
            }
        }
        bool planned = await queue.PlanOutboxDraftsAsync(now, token);
        Status = issue ?? (targets.Count == 0 ? "等待添加发布账号。" :
            "接收新成片至" + string.Join("、", targets.Select(p => PublishPlatforms.Names[p])) + (prefs.AutoPublishEnabled ? "，自动排期并确认。" : "，自动发布已暂停。"));
        return added > 0 || planned || Status != oldStatus;
    }

    private async Task BaselineAsync(List<PublishMedia> files, CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        var prefs = await db.Preferences.SingleAsync(token);
        if (prefs.InboxInitialized) return;
        foreach (var film in files)
            db.InboxBaseline.Add(new() { VideoPath = film.File, VideoSha256 = film.ExpectedSha });
        prefs.InboxInitialized = true;
        await db.SaveChangesAsync(token);
        await tx.CommitAsync(token);
    }

    private async Task<string?> ReadFinishedHashAsync(PublishMedia media, bool firstRun, CancellationToken token, bool extra = false)
    {
        var observations = extra ? _extraFiles : _files;
        var info = new FileInfo(media.File);
        if (!info.Exists || info.Length == 0) return null;
        var stamp = new Observation(info.Length, info.LastWriteTimeUtc.Ticks, media.ExpectedSha);
        bool unchanged = observations.TryGetValue(media.File, out var previous)
            && previous.Bytes == stamp.Bytes && previous.Written == stamp.Written && previous.Expected == stamp.Expected;
        if (unchanged && previous!.Sha.Length > 0) return previous.Sha;
        observations[media.File] = stamp;
        // The production exporter atomically renames and commits a hash. A manually
        // copied file must also stay unchanged over two scans and have no active writer.
        if (!firstRun && !unchanged && media.ExpectedSha.Length == 0) return null;
        await using var stream = new FileStream(media.File, FileMode.Open, FileAccess.Read, FileShare.Read, 81920, true);
        var sha = Convert.ToHexString(await SHA256.HashDataAsync(stream, token)).ToLowerInvariant();
        if (media.ExpectedSha.Length > 0 && !string.Equals(sha, media.ExpectedSha, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("文件与正式交付记录不一致。");
        observations[media.File] = stamp with { Sha = sha };
        return sha;
    }
}
