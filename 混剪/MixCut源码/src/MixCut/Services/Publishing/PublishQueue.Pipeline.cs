using Microsoft.EntityFrameworkCore;

namespace MixCut.Services.Publishing;

public sealed partial class PublishQueue
{
    internal async Task RefreshInboxCopyAsync(PublishMedia media, CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await using var transaction = await db.Database.BeginTransactionAsync(token);
        var tasks = await db.Tasks.Where(t => t.AutoImported && t.VideoPath == media.File && t.VideoSha256 == media.ExpectedSha &&
            (t.Status == "draft" || t.Status == "confirmed")).ToListAsync(token);
        foreach (var task in tasks)
        {
            if (task.PublishTextHash == media.PublishTextHash)
            {
                if (task.Status == "draft" && media.CopyIssue.Length > 0 && task.PlanNote.Length == 0) task.PlanNote = media.CopyIssue;
                continue;
            }
            task.PublishTextHash = media.PublishTextHash;
            task.SourceApprovalId = media.SourceApprovalId;
            if (media.PublishTextHash.Length > 0)
            {
                task.Title = InboxPublishingCopy.TitleForPlatform(media.Title, task.Platform, media.Description, media.Tags);
                task.Description = media.Description;
                task.Tags = media.Tags;
            }
            task.PlanNote = media.CopyIssue;
            task.Status = "draft";
            task.ConfirmedAt = null;
        }
        await db.SaveChangesAsync(token);
        await transaction.CommitAsync(token);
    }
    public async Task<bool> GetAutoPublishAsync(CancellationToken token = default)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        return await db.Preferences.Select(p => p.AutoPublishEnabled).SingleAsync(token);
    }

    public async Task SetAutoPublishAsync(bool enabled, CancellationToken token = default)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await db.Preferences.ExecuteUpdateAsync(q => q.SetProperty(p => p.AutoPublishEnabled, enabled), token);
        if (enabled) await ReplanAutoAsync(DateTime.Now, token);
    }

    public async Task RetractBatchAsync(string batchKey, CancellationToken token = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(batchKey);
        await using var db = await factory.CreateDbContextAsync(token);
        await using var transaction = await db.Database.BeginTransactionAsync(token);
        if (!await db.RetractedBatches.AnyAsync(b => b.BatchKey == batchKey, token))
            db.RetractedBatches.Add(new() { BatchKey = batchKey, WithdrawnAt = DateTime.Now });
        await db.Tasks.Where(t => t.BatchKey == batchKey && (t.Status == "draft" || t.Status == "confirmed"))
            .ExecuteUpdateAsync(q => q.SetProperty(t => t.Status, "withdrawn")
                .SetProperty(t => t.ConfirmedAt, (DateTime?)null)
                .SetProperty(t => t.PlanNote, "原稿的审批已撤回"), token);
        await db.SaveChangesAsync(token);
        await transaction.CommitAsync(token);
    }

    public async Task RetryFailedAsync(Guid id, CancellationToken token = default)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var evidence = await db.Tasks.AsNoTracking().Where(t => t.Id == id).Select(t => t.UploadEvidence).SingleOrDefaultAsync(token);
        if (HasSubmissionEvidence(evidence ?? "")) throw new InvalidOperationException("已经尝试提交，请核对平台作品，不能重试上传。");
        var changed = await db.Tasks.Where(t => t.Id == id && t.Status == "failed" && t.PublishedAt == null && t.PostUrl == "" && t.UploadEvidence == evidence)
            .ExecuteUpdateAsync(q => q.SetProperty(t => t.Status, "draft").SetProperty(t => t.ConfirmedAt, (DateTime?)null)
                .SetProperty(t => t.ScheduledAt, (DateTime?)null).SetProperty(t => t.Error, ""), token);
        if (changed != 1) throw new InvalidOperationException("可重新排期的失败任务已发生变化，请刷新后核对。");
    }
}
