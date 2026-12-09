using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261128000100_PublishInbox")]
public sealed class Inbox : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.AddColumn<bool>("AutoImportEnabled", "PublishPreferences", nullable: false, defaultValue: true);
        migration.AddColumn<bool>("InboxInitialized", "PublishPreferences", nullable: false, defaultValue: false);
        migration.AddColumn<bool>("AutoImported", "PublishTasks", nullable: false, defaultValue: false);
        migration.Sql("""
            CREATE TABLE PublishInboxBaseline (
                VideoPath TEXT NOT NULL COLLATE NOCASE, VideoSha256 TEXT NOT NULL,
                PRIMARY KEY (VideoPath,VideoSha256)
            );
            """);
    }

    protected override void Down(MigrationBuilder migration)
    {
        migration.DropTable("PublishInboxBaseline");
        migration.Sql("""
            ALTER TABLE PublishTasks DROP COLUMN AutoImported;
            ALTER TABLE PublishPreferences DROP COLUMN InboxInitialized;
            ALTER TABLE PublishPreferences DROP COLUMN AutoImportEnabled;
            """);
    }
}
