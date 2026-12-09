using System.IO;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services;

public class PipelinePublicationTests
{
    [Fact]
    public async Task RevokedApprovalWithdrawsOnlyUnsentRowsAndSuppressesLateImport()
    {
        await using var fixture = new PublishingFixture();
        await fixture.Initialize();
        var queue = new PublishQueue(fixture);
        const string batch = "auto-approval-1";
        await using (var db = fixture.CreateDbContext())
        {
            foreach (var state in new[] { "draft", "confirmed", "published" })
                db.Tasks.Add(new() { Platform = "douyin", BatchKey = batch, Status = state });
            await db.SaveChangesAsync();
        }
        await queue.RetractBatchAsync(batch);
        await queue.RetractBatchAsync(batch);
        var rows = await queue.ListAsync();
        Assert.Equal(2, rows.Count(t => t.Status == "withdrawn"));
        Assert.Single(rows, t => t.Status == "published");
        string path = Path.Combine(fixture.Folder.FullName, "late.mp4");
        await File.WriteAllTextAsync(path, "isolated inbox fixture");
        var imported = await queue.ImportOutboxFileAsync(new(path, batch, "撤回稿"), ["douyin"], default);
        Assert.Equal(0, imported.Added);
        await using var check = fixture.CreateDbContext();
        Assert.Equal(1, await check.RetractedBatches.CountAsync());
    }
}
