using Microsoft.EntityFrameworkCore;
using Serilog;

namespace MixCut.Services.TaskCenter;

public static class TaskStatus
{
    public const string Queued = "queued", WaitingGpu = "waiting_gpu", Running = "running",
        Succeeded = "succeeded", Failed = "failed", Cancelled = "cancelled", Interrupted = "interrupted";

    // Running takes precedence; queued work remains active before terminal aggregation.
    public static string Aggregate(IEnumerable<string> statuses)
    {
        var values = statuses.ToArray();
        if (values.Length == 0) return Queued;
        if (values.Contains(Running)) return Running;
        if (values.Contains(WaitingGpu)) return WaitingGpu;
        if (values.Contains(Queued)) return Queued;
        if (values.Contains(Failed)) return Failed;
        if (values.Contains(Interrupted)) return Interrupted;
        if (values.All(s => s == Succeeded)) return Succeeded;
        if (values.All(s => s == Cancelled)) return Cancelled;
        // A mixture of completed and cancelled children did not complete successfully.
        if (values.All(s => s == Succeeded || s == Cancelled)) return Cancelled;
        throw new ArgumentException("Unknown task status", nameof(statuses));
    }

    public static bool CanRetry(string status) => status is Failed or Interrupted or Cancelled;

    /// <summary>Call only after acquiring the task-center worker's exclusive process lease.</summary>
    public static async Task<int> RecoverInterruptedAsync(TaskCenterDb db, DateTime now, CancellationToken ct = default)
    {
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        var running = await db.Tasks.Where(t => t.Status == Running).ToListAsync(ct);
        var parentIds = running.Where(t => t.ParentId.HasValue).Select(t => t.ParentId!.Value).Distinct().ToArray();
        foreach (var task in running)
        {
            task.Status = Interrupted;
            task.FinishedAt = now;
        }
        await db.SaveChangesAsync(ct);
        foreach (var parentId in parentIds)
        {
            var parent = await db.Tasks.SingleOrDefaultAsync(t => t.Id == parentId, ct);
            if (parent == null) continue;
            var children = await db.Tasks.Where(t => t.ParentId == parentId).ToListAsync(ct);
            parent.Status = Aggregate(children.Select(t => t.Status));
            parent.Progress = children.Average(t => t.Progress);
            parent.EtaSeconds = null;
            parent.FinishedAt = parent.Status is Queued or WaitingGpu or Running ? null : now;
        }
        await db.SaveChangesAsync(ct);
        await transaction.CommitAsync(ct);
        foreach (var task in running)
        {
            try
            {
                var path = string.IsNullOrWhiteSpace(task.LogPath)
                    ? System.IO.Path.Combine(MixCut.Utilities.AppPaths.Root, "tasks", task.Id.ToString(), "task.log")
                    : task.LogPath;
                System.IO.Directory.CreateDirectory(System.IO.Path.GetDirectoryName(path)!);
                await System.IO.File.AppendAllTextAsync(path, $"{now:O} [TaskCenterDiag] 程序中断，任务已标记为中断。{Environment.NewLine}", ct);
            }
            catch (Exception ex) when (ex is System.IO.IOException or UnauthorizedAccessException)
            { Log.Warning(ex, "[TaskCenterDiag] 无法写入任务恢复日志 {TaskId}", task.Id); }
        }
        Log.Information("[TaskCenterDiag] 已恢复 {Count} 个中断任务", running.Count);
        return running.Count;
    }
}
