using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261205000100_PublishingCadence")]
public sealed class PublishingCadence : Migration
{
    protected override void Up(MigrationBuilder m)
    {
        m.AddColumn<int>("DouyinGapMinutes", "PublishPreferences", nullable: false, defaultValue: 60);
        m.AddColumn<int>("LoginCheckHours", "PublishPreferences", nullable: false, defaultValue: 24);
        m.AddColumn<DateTime>("LastBackgroundCheckAt", "PublishAccounts", nullable: true);
    }
    protected override void Down(MigrationBuilder m) => throw new NotSupportedException();
}
