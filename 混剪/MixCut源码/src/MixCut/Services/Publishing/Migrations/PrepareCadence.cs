using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;
[DbContext(typeof(PublishingDb))]
[Migration("20261205000200_PrepareCadence")]
public sealed class PrepareCadence : Migration
{
    protected override void Up(MigrationBuilder m) => m.AddColumn<DateTime>("LastDouyinPrepareAt", "PublishAccounts", nullable: true);
    protected override void Down(MigrationBuilder m) => throw new NotSupportedException();
}
