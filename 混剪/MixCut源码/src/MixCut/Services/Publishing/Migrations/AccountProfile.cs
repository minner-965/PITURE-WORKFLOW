using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;
[DbContext(typeof(PublishingDb))]
[Migration("20261204000200_AccountProfile")]
public sealed class AccountProfile : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.AddColumn<string>("PlatformNickname", "PublishAccounts", nullable: true);
        migration.AddColumn<string>("PlatformHandle", "PublishAccounts", nullable: true);
        migration.AddColumn<string>("AvatarUrl", "PublishAccounts", nullable: true);
    }
    protected override void Down(MigrationBuilder migration)
    {
        migration.DropColumn("PlatformNickname", "PublishAccounts");
        migration.DropColumn("PlatformHandle", "PublishAccounts");
        migration.DropColumn("AvatarUrl", "PublishAccounts");
    }
}
