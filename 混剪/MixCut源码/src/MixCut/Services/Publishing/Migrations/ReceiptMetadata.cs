using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261202000300_ReceiptMetadata")]
public sealed class ReceiptMetadata : Migration
{
    protected override void Up(MigrationBuilder m)
    {
        foreach (var name in new[] { "PublishTextHash", "SourceApprovalId", "UploadEvidence" })
            m.AddColumn<string>(name, "PublishTasks", nullable: false, defaultValue: "");
    }
    protected override void Down(MigrationBuilder m)
    {
        foreach (var name in new[] { "PublishTextHash", "SourceApprovalId", "UploadEvidence" })
            m.Sql($"ALTER TABLE PublishTasks DROP COLUMN {name}");
    }
}
