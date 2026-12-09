using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261127000100_PublishAccounts")]
public sealed class Accounts : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.Sql("""
            CREATE TABLE PublishAccounts (
                Id TEXT NOT NULL PRIMARY KEY, Platform TEXT NOT NULL, Name TEXT NOT NULL COLLATE NOCASE,
                Stage TEXT NOT NULL, "Group" TEXT NOT NULL, Note TEXT NOT NULL, Paused INTEGER NOT NULL,
                DailyLimitOverride INTEGER NULL, LoginStatus TEXT NOT NULL, LastLoginAt TEXT NULL, LastCheckedAt TEXT NULL
            );
            CREATE UNIQUE INDEX IX_PublishAccounts_Platform_Name ON PublishAccounts (Platform, Name);
            CREATE TABLE PublishPreferences (Id INTEGER NOT NULL PRIMARY KEY, CheckTime TEXT NOT NULL, LastDailyCheck TEXT NOT NULL);
            INSERT INTO PublishPreferences (Id,CheckTime,LastDailyCheck) VALUES (1,'08:00','');
            """);
    }
    protected override void Down(MigrationBuilder migration)
    {
        migration.DropTable("PublishPreferences");
        migration.DropTable("PublishAccounts");
    }
}
