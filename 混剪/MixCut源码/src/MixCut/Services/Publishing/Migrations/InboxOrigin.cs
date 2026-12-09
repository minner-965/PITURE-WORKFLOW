using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;
[DbContext(typeof(PublishingDb))]
[Migration("20261130000400_PublishInboxOrigin")]
public sealed class InboxOrigin : Migration
{
    protected override void Up(MigrationBuilder m) => m.AddColumn<string>("InboxOrigin", "PublishTasks", nullable: false, defaultValue: "");
    protected override void Down(MigrationBuilder m) => m.Sql("ALTER TABLE PublishTasks DROP COLUMN InboxOrigin;");
}
