using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261128000300_InboxPlatforms")]
public sealed class InboxPlatforms : Migration
{
    protected override void Up(MigrationBuilder migration) =>
        migration.AddColumn<string>("AutoImportPlatforms", "PublishPreferences", nullable: false, defaultValue: "douyin,xiaohongshu,channels");

    protected override void Down(MigrationBuilder migration) =>
        migration.Sql("ALTER TABLE PublishPreferences DROP COLUMN AutoImportPlatforms;");
}
