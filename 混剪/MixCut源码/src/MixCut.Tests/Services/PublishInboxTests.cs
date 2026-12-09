using System.IO;
using System.Security.Cryptography;
using Microsoft.Data.Sqlite;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services;

public class PublishInboxTests
{
    private static readonly DateTime Now = new(2026, 11, 27, 9, 0, 0);

    [Fact]
    public async Task PathBaselineCoversDesktopAndCliRootSpellingsAndAutomaticQueueImports()
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        var root = Directory.CreateDirectory(Path.Combine(f.Folder.FullName, "workspace")).FullName;
        try
        {
            var outbox = Directory.CreateDirectory(Path.Combine(root, "矩阵成片", "02-公众号科普"));
            var file = Path.Combine(outbox.FullName, "既有.mp4");
            await File.WriteAllTextAsync(file, "new version at old path");
            await using (var db = f.CreateDbContext())
            {
                db.InboxBaseline.Add(new() { VideoPath = file, VideoSha256 = "*" });
                var prefs = db.Preferences.Single();
                prefs.AutoImportEnabled = true;
                prefs.InboxInitialized = true;
                await db.SaveChangesAsync();
            }
            var queue = new PublishQueue(f);
            var inbox = new PublishInbox(f, queue);
            foreach (var spelling in new[] { root.Replace(Path.DirectorySeparatorChar, '/'), Path.Combine(root, "."), root })
            {
                await inbox.ScanAsync(spelling, Now, default);
                await inbox.ScanAsync(spelling, Now.AddMinutes(1), default);
            }
            var repeat = await queue.ImportOutboxFileAsync(new PublishMedia(file.Replace(Path.DirectorySeparatorChar, '/')), ["douyin"], default);
            Assert.Equal(0, repeat.Added);
            Assert.Empty(await queue.ListAsync());
        }
        finally { Directory.Delete(root, recursive: true); }
    }

    [Fact]
    public async Task NewFilesEnterAsScheduledDraftsAndWithdrawalsDoNotReappear()
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        string workspace = Path.Combine(f.Folder.FullName, "workspace");
        var factory = Directory.CreateDirectory(Path.Combine(workspace, "矩阵成片", "01-工厂混剪"));
        var article = Directory.CreateDirectory(Path.Combine(workspace, "矩阵成片", "02-公众号科普"));
        try
        {
            var q = new PublishQueue(f);
            var inbox = new PublishInbox(f, q);
            foreach (var p in new[] { "douyin", "xiaohongshu" })
                await f.Accounts.SaveAsync(new PublishAccount { Platform = p, Name = "测试", LoginStatus = "ok" });
            await File.WriteAllTextAsync(Path.Combine(factory.FullName, "01-历史.mp4"), "existing file");
            await inbox.ScanAsync(workspace, Now, default);
            Assert.Empty(await q.ListAsync());

            string a = Path.Combine(article.FullName, "032-系列-024-2025-03-13-节日礼盒.mp4");
            string b = Path.Combine(factory.FullName, "02-打样.mp4");
            await File.WriteAllTextAsync(a, "clip a");
            await File.WriteAllTextAsync(b, "clip b");
            await inbox.ScanAsync(workspace, Now, default);
            Assert.Empty(await q.ListAsync());
            await inbox.ScanAsync(workspace, Now, default);
            var rows = await q.ListAsync();
            Assert.Equal(4, rows.Count);
            Assert.All(rows, t =>
            {
                Assert.True(t.AutoImported);
                Assert.Equal("draft", t.Status);
                Assert.Null(t.ConfirmedAt);
                Assert.NotNull(t.AccountId);
                Assert.NotNull(t.ScheduledAt);
                Assert.Contains(t.Title, new[] { "节日礼盒", "打样" });
            });
            await q.WithdrawAsync(rows.Select(t => t.Id));
            File.Move(a, Path.Combine(article.FullName, "改名.mp4"));
            var reopened = new PublishInbox(f, new PublishQueue(f));
            await reopened.ScanAsync(workspace, Now.AddMinutes(5), default);
            await reopened.ScanAsync(workspace, Now.AddMinutes(6), default);
            Assert.Equal(4, (await q.ListAsync()).Count);
            Assert.All(await q.ListAsync(), t => Assert.Equal("withdrawn", t.Status));
        }
        finally { Directory.Delete(workspace, true); }
    }

    [Fact]
    public async Task LedgerHashGatesImportAndOfflineDeliveryIsRecoveredAfterRestart()
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        string workspace = Path.Combine(f.Folder.FullName, "workspace");
        var folder = Directory.CreateDirectory(Path.Combine(workspace, "矩阵成片", "02-公众号科普"));
        var studio = Directory.CreateDirectory(Path.Combine(workspace, "矩阵制片"));
        try
        {
            var q = new PublishQueue(f);
            var inbox = new PublishInbox(f, q);
            await inbox.ScanAsync(workspace, Now, default);
            string name = "032-系列-024-2025-03-13-节日礼盒.mp4";
            string path = Path.Combine(folder.FullName, name);
            byte[] complete = [3, 2, 1];
            string sha = Convert.ToHexString(SHA256.HashData(complete)).ToLowerInvariant();
            using (var conn = new SqliteConnection(new SqliteConnectionStringBuilder
            { DataSource = Path.Combine(studio.FullName, "交付记录.sqlite3"), Pooling = false }.ToString()))
            {
                conn.Open();
                using var cmd = conn.CreateCommand();
                cmd.CommandText = "CREATE TABLE films(channel TEXT,id TEXT,name TEXT,sha TEXT); INSERT INTO films VALUES ('article','inspection-024',$name,$sha)";
                cmd.Parameters.AddWithValue("$name", name);
                cmd.Parameters.AddWithValue("$sha", sha);
                cmd.ExecuteNonQuery();
            }
            var account = new PublishAccount { Platform = "douyin", Name = "测试" };
            await f.Accounts.SaveAsync(account);
            await File.WriteAllBytesAsync(path, [3]);
            var reopened = new PublishInbox(f, q);
            await reopened.ScanAsync(workspace, Now, default);
            Assert.Empty(await q.ListAsync());
            await File.WriteAllBytesAsync(path, complete);
            await reopened.SetEnabledAsync(false);
            await reopened.ScanAsync(workspace, Now, default);
            Assert.Empty(await q.ListAsync());
            await reopened.SetEnabledAsync(true);
            await reopened.ScanAsync(workspace, Now, default);
            var task = Assert.Single(await q.ListAsync());
            Assert.Equal("节日礼盒", task.Title);
            Assert.Equal("article/inspection-024", task.BatchKey);
            Assert.Equal(sha, task.VideoSha256);
            Assert.Null(task.ScheduledAt);
            await using (var db = f.CreateDbContext())
            {
                (await db.Accounts.FindAsync(account.Id))!.LoginStatus = "ok";
                await db.SaveChangesAsync();
            }
            await reopened.ScanAsync(workspace, Now.AddMinutes(1), default);
            task = Assert.Single(await q.ListAsync());
            Assert.Equal(account.Id, task.AccountId);
            Assert.Null(task.ConfirmedAt);
            Assert.Equal("draft", task.Status);
            Assert.NotNull(task.ScheduledAt);
            await q.ConfirmAsync([task.Id], Now);
            await reopened.ScanAsync(workspace, Now.AddHours(3), default);
            Assert.Equal("confirmed", Assert.Single(await q.ListAsync()).Status);
        }
        finally
        {
            SqliteConnection.ClearAllPools();
            Directory.Delete(workspace, true);
        }
    }

    [Fact]
    public async Task FolderSelectionOnlyCreatesDraftsForTheTwoChosenPlatformsAfterRestart()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var workspace = Directory.CreateDirectory(Path.Combine(f.Folder.FullName, "matrix")).FullName;
        var folder = Directory.CreateDirectory(Path.Combine(workspace, "矩阵成片", "02-公众号科普"));
        try
        {
            var queue = new PublishQueue(f);
            var inbox = new PublishInbox(f, queue);
            foreach (var platform in new[] { "douyin", "channels", "xiaohongshu" })
                await f.Accounts.SaveAsync(new PublishAccount { Platform = platform, Name = "测试", LoginStatus = "ok", LastLoginAt = Now });
            await inbox.SetPlatformsAsync(["douyin", "channels"]);
            await Assert.ThrowsAsync<ArgumentException>(() => inbox.SetPlatformsAsync([]));
            await inbox.ScanAsync(workspace, Now, default);
            await File.WriteAllTextAsync(Path.Combine(folder.FullName, "新成片.mp4"), "new file");
            var reopened = new PublishInbox(f, queue);
            await reopened.ScanAsync(workspace, Now.AddMinutes(1), default);
            await reopened.ScanAsync(workspace, Now.AddMinutes(2), default);
            var tasks = await queue.ListAsync();
            Assert.Equal(new[] { "channels", "douyin" }, tasks.Select(t => t.Platform).Order().ToArray());
            Assert.All(tasks, t => { Assert.True(t.AutoImported); Assert.Equal("draft", t.Status); Assert.Null(t.ConfirmedAt); });
        }
        finally { Directory.Delete(workspace, true); }
    }
    [Fact]
    public async Task ExtraInboxImportsOnlyStableTopLevelOnceAndKeepsTestAccount()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var a = new PublishAccount { Platform = "douyin", Name = "test", LoginStatus = "ok" };
        await f.Accounts.SaveAsync(a);
        string dir = Path.Combine(f.Folder.FullName, "extra"); Directory.CreateDirectory(dir);
        Directory.CreateDirectory(Path.Combine(dir, "nested"));
        await File.WriteAllTextAsync(Path.Combine(dir, "film.mp4"), "film");
        await File.WriteAllTextAsync(Path.Combine(dir, "nested", "other.mp4"), "other");
        var queue = new PublishQueue(f); var inbox = new PublishInbox(f, queue);
        await inbox.ConfigureExtraAsync(dir, "douyin", a.Id, true);
        Assert.Equal(0, await inbox.ScanExtraAsync());
        Assert.Empty(await queue.ListAsync());
        Assert.Equal(1, await inbox.ScanExtraAsync());
        Assert.Single(await queue.ListAsync());
        Assert.Equal(0, await inbox.ScanExtraAsync());
        var row = Assert.Single(await queue.ListAsync());
        Assert.True(row.IsTest); Assert.Equal(a.Id, row.AccountId); Assert.Equal("draft", row.Status);
        Assert.Null(row.ConfirmedAt); Assert.Null(row.ScheduledAt);
        Directory.Delete(dir, true);
    }
}

