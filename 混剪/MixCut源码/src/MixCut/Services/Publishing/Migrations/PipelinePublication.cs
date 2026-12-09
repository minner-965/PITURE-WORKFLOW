using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261202000100_PipelinePublication")]
public sealed class PipelinePublication : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.AddColumn<bool>("AutoPublishEnabled", "PublishPreferences", nullable: false, defaultValue: false);
        migration.AddColumn<string>("ContentType", "PublishTasks", nullable: false, defaultValue: "");
        migration.Sql(@"UPDATE PublishTasks SET ContentType = CASE WHEN VideoPath LIKE '%02-公众号科普%' OR BatchKey LIKE 'article/%' THEN 'article' WHEN VideoPath LIKE '%01-工厂混剪%' OR BatchKey LIKE 'factory/%' THEN 'factory' ELSE '' END WHERE ContentType = ''");
        migration.Sql("CREATE TABLE RetractedPublishBatches (BatchKey TEXT NOT NULL PRIMARY KEY, WithdrawnAt TEXT NOT NULL)");
    }

    protected override void Down(MigrationBuilder migration)
    {
        migration.DropTable("RetractedPublishBatches");
        migration.Sql("ALTER TABLE PublishTasks DROP COLUMN ContentType");
        migration.Sql("ALTER TABLE PublishPreferences DROP COLUMN AutoPublishEnabled");
    }
}
