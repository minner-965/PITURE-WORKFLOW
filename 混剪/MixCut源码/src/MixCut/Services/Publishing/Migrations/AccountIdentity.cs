using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
namespace MixCut.Services.Publishing.Migrations;
[DbContext(typeof(PublishingDb))]
[Migration("20261204000100_AccountIdentity")]
public sealed class AccountIdentity : Migration
{
    protected override void Up(MigrationBuilder migration)
    {
        migration.Sql("ALTER TABLE PublishAccounts ADD COLUMN PlatformUserId TEXT NULL;");
        migration.Sql("DROP INDEX IF EXISTS IX_PublishAccounts_Platform_Name;");
        migration.Sql("CREATE INDEX IX_PublishAccounts_Platform_Name ON PublishAccounts (Platform,Name);");
        migration.Sql("CREATE UNIQUE INDEX IX_PublishAccounts_Platform_PlatformUserId ON PublishAccounts (Platform,PlatformUserId) WHERE PlatformUserId IS NOT NULL;");
        migration.Sql("UPDATE PublishAccounts SET LoginStatus='expired' WHERE Platform IN ('douyin','xiaohongshu');");
    }
    protected override void Down(MigrationBuilder migration) => throw new NotSupportedException("账号身份迁移不可自动回退。");
}
