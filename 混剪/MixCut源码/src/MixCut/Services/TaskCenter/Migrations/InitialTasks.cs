using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.TaskCenter.Migrations;

[DbContext(typeof(TaskCenterDb))]
[Migration("20261129000100_ProductionTasks")]
public sealed class InitialTasks : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.Sql("""
            CREATE TABLE ProductionTasks (
                Id TEXT NOT NULL PRIMARY KEY, ParentId TEXT NULL, DisplayNo INTEGER NOT NULL,
                Pipeline TEXT NOT NULL, Kind TEXT NOT NULL, Title TEXT NOT NULL, Status TEXT NOT NULL,
                GpuClass TEXT NOT NULL, StagesJson TEXT NOT NULL, Progress REAL NOT NULL, EtaSeconds INTEGER NULL,
                PayloadJson TEXT NOT NULL, OutputsJson TEXT NOT NULL, Error TEXT NULL, Pinned INTEGER NOT NULL,
                DeadlineAt TEXT NULL, NightOnly INTEGER NOT NULL, Attempt INTEGER NOT NULL, CreatedAt TEXT NOT NULL,
                QueuedAt TEXT NULL, StartedAt TEXT NULL, FinishedAt TEXT NULL, LogPath TEXT NOT NULL
            );
            CREATE INDEX IX_ProductionTasks_Status_Pinned_DeadlineAt_QueuedAt ON ProductionTasks (Status, Pinned, DeadlineAt, QueuedAt);
            CREATE INDEX IX_ProductionTasks_ParentId ON ProductionTasks (ParentId);
            """);
    }
    protected override void Down(MigrationBuilder migration) => migration.DropTable("ProductionTasks");
}
