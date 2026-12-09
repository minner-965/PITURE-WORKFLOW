using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261127000200_PublishTasks")]
public sealed class Tasks : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.AddColumn<int>("ConsecutiveFailures", "PublishAccounts", nullable: false, defaultValue: 0);
        migration.AddColumn<int>("GapMinutes", "PublishPreferences", nullable: false, defaultValue: 180);
        migration.AddColumn<string>("Windows", "PublishPreferences", nullable: false, defaultValue: "09:00-11:30,12:00-13:30,17:30-21:30");
        migration.Sql("""
            CREATE TABLE PublishTasks (
                Id TEXT NOT NULL PRIMARY KEY, Platform TEXT NOT NULL, AccountId TEXT NULL REFERENCES PublishAccounts(Id) ON DELETE SET NULL,
                BatchKey TEXT NOT NULL, VideoPath TEXT NOT NULL, VideoSha256 TEXT NOT NULL, Title TEXT NOT NULL, Description TEXT NOT NULL, Tags TEXT NOT NULL,
                CreatedAt TEXT NOT NULL, ScheduledAt TEXT NULL, ConfirmedAt TEXT NULL, StartedAt TEXT NULL, PublishedAt TEXT NULL,
                Status TEXT NOT NULL, PostUrl TEXT NOT NULL, Error TEXT NOT NULL, Screenshot TEXT NOT NULL, NeedsLogin INTEGER NOT NULL, PlanNote TEXT NOT NULL
            );
            CREATE INDEX IX_PublishTasks_Status_ScheduledAt ON PublishTasks(Status,ScheduledAt);
            CREATE INDEX IX_PublishTasks_AccountId_PublishedAt ON PublishTasks(AccountId,PublishedAt);
            """);
    }
    protected override void Down(MigrationBuilder migration)
    {
        migration.DropTable("PublishTasks");
        migration.Sql("""
            ALTER TABLE PublishPreferences DROP COLUMN Windows;
            ALTER TABLE PublishPreferences DROP COLUMN GapMinutes;
            ALTER TABLE PublishAccounts DROP COLUMN ConsecutiveFailures;
            """);
    }
}
