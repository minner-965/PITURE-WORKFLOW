using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.TaskCenter;
using Xunit;
using State = MixCut.Services.TaskCenter.TaskStatus;

namespace MixCut.Tests.Services;

public class TaskCenterDbTests
{
    [Theory]
    [InlineData("running", "failed", "running")]
    [InlineData("queued", "failed", "queued")]
    [InlineData("waiting_gpu", "queued", "waiting_gpu")]
    [InlineData("succeeded", "failed", "failed")]
    [InlineData("succeeded", "interrupted", "interrupted")]
    [InlineData("succeeded", "succeeded", "succeeded")]
    [InlineData("cancelled", "cancelled", "cancelled")]
    public void AggregatesChildren(string first, string second, string result) =>
        Assert.Equal(result, State.Aggregate([first, second]));

    [Fact]
    public async Task MigrationAndRecoveryPreserveQueuedTasksAndAreIdempotent()
    {
        await using var connection = new SqliteConnection("Data Source=:memory:");
        await connection.OpenAsync();
        var options = new DbContextOptionsBuilder<TaskCenterDb>().UseSqlite(connection,
            sqlite => sqlite.MigrationsHistoryTable("__MixCutTaskCenterMigrations")).Options;
        await using var db = new TaskCenterDb(options);
        await db.Database.MigrateAsync();
        var folder = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "mixcut-task-test-" + Guid.NewGuid());
        var parent = new ProductionTask { Status = State.Running, LogPath = System.IO.Path.Combine(folder, "parent.log") };
        db.Tasks.AddRange(parent, new ProductionTask { ParentId = parent.Id, Status = State.Running, Progress = 0.5,
                LogPath = System.IO.Path.Combine(folder, "task.log") },
            new ProductionTask { ParentId = parent.Id, Status = State.Queued },
            new ProductionTask { Status = State.WaitingGpu });
        await db.SaveChangesAsync();
        var now = new DateTime(2026, 11, 29, 12, 0, 0, DateTimeKind.Utc);
        Assert.Equal(2, await State.RecoverInterruptedAsync(db, now));
        Assert.Equal(0, await State.RecoverInterruptedAsync(db, now));
        var tasks = await db.Tasks.AsNoTracking().ToListAsync();
        Assert.Equal(now, Assert.Single(tasks, t => t.Status == State.Interrupted).FinishedAt);
        var recoveredParent = Assert.Single(tasks, t => t.Id == parent.Id);
        Assert.Equal(State.Queued, recoveredParent.Status);
        Assert.Equal(0.25, recoveredParent.Progress);
        Assert.True(System.IO.File.Exists(System.IO.Path.Combine(folder, "task.log")));
        System.IO.Directory.Delete(folder, true);
        Assert.Equal(2, tasks.Count(t => t.Status == State.Queued));
        Assert.Single(tasks, t => t.Status == State.WaitingGpu);
    }
}
