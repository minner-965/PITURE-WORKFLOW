using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;
[DbContext(typeof(PublishingDb))]
[Migration("20261130000300_PublishTestTasks")]
public sealed class TestTasks : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.AddColumn<bool>("IsTest", "PublishTasks", nullable: false, defaultValue: false);
        migration.AddColumn<bool>("RequirePublic", "PublishTasks", nullable: false, defaultValue: false);
        migration.AddColumn<string>("ExtraInboxPath", "PublishPreferences", nullable: false, defaultValue: "");
        migration.AddColumn<string>("ExtraInboxPlatform", "PublishPreferences", nullable: false, defaultValue: "");
        migration.AddColumn<Guid>("ExtraInboxAccountId", "PublishPreferences", nullable: true);
        migration.AddColumn<bool>("ExtraInboxIsTest", "PublishPreferences", nullable: false, defaultValue: false);
    }
    protected override void Down(MigrationBuilder migration) => migration.Sql("ALTER TABLE PublishTasks DROP COLUMN IsTest; ALTER TABLE PublishTasks DROP COLUMN RequirePublic;");
}
