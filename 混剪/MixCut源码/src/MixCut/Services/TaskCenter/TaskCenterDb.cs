using Microsoft.EntityFrameworkCore;

namespace MixCut.Services.TaskCenter;

public sealed class ProductionTask
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid? ParentId { get; set; }
    public long DisplayNo { get; set; }
    public string Pipeline { get; set; } = "mixcut";
    public string Kind { get; set; } = "";
    public string Title { get; set; } = "";
    public string Status { get; set; } = TaskStatus.Queued;
    public string GpuClass { get; set; } = "none";
    public string StagesJson { get; set; } = "[]";
    public double Progress { get; set; }
    public int? EtaSeconds { get; set; }
    public string PayloadJson { get; set; } = "{}";
    public string OutputsJson { get; set; } = "[]";
    public string? Error { get; set; }
    public bool Pinned { get; set; }
    public DateTime? DeadlineAt { get; set; }
    public bool NightOnly { get; set; }
    public int Attempt { get; set; }
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public DateTime? QueuedAt { get; set; }
    public DateTime? StartedAt { get; set; }
    public DateTime? FinishedAt { get; set; }
    public string LogPath { get; set; } = "";
}

public sealed class TaskCenterDb(DbContextOptions<TaskCenterDb> options) : DbContext(options)
{
    public DbSet<ProductionTask> Tasks => Set<ProductionTask>();
    protected override void OnModelCreating(ModelBuilder builder)
    {
        var task = builder.Entity<ProductionTask>();
        task.ToTable("ProductionTasks");
        task.HasIndex(t => new { t.Status, t.Pinned, t.DeadlineAt, t.QueuedAt });
        task.HasIndex(t => t.ParentId);
    }
}
