using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261128000200_PublishTaskNetwork")]
public sealed class TaskNetwork : Migration
{
    protected override void Up(MigrationBuilder migration) =>
        migration.AddColumn<bool>("DirectConnection", "PublishTasks", nullable: false, defaultValue: false);

    protected override void Down(MigrationBuilder migration) =>
        migration.Sql("ALTER TABLE PublishTasks DROP COLUMN DirectConnection;");
}
