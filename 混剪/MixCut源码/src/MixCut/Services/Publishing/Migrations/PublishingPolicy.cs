using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MixCut.Services.Publishing.Migrations;

[DbContext(typeof(PublishingDb))]
[Migration("20261202000200_PublishingPolicy")]
public sealed class PublishingPolicy : Migration
{
    protected override void Up(MigrationBuilder m)
    {
        m.AddColumn<int>("GapMinutesOverride", "PublishAccounts", nullable: true);
        m.AddColumn<string>("WindowsOverride", "PublishAccounts", nullable: true);
        m.AddColumn<string>("ContentTypes", "PublishAccounts", nullable: false, defaultValue: "factory,article");
        m.AddColumn<int>("FactoryRatio", "PublishAccounts", nullable: false, defaultValue: 1);
        m.AddColumn<int>("ArticleRatio", "PublishAccounts", nullable: false, defaultValue: 1);
        m.AddColumn<int>("DailyLimit", "PublishPreferences", nullable: true);
        m.AddColumn<int>("AccountsPerPlatform", "PublishPreferences", nullable: false, defaultValue: 1);
        m.AddColumn<bool>("DeclareAiDouyin", "PublishPreferences", nullable: false, defaultValue: true);
        m.AddColumn<bool>("DeclareAiXiaohongshu", "PublishPreferences", nullable: false, defaultValue: true);
        m.AddColumn<bool>("DeclareAiChannels", "PublishPreferences", nullable: false, defaultValue: true);
        m.Sql("UPDATE PublishPreferences SET GapMinutes=0 WHERE GapMinutes=180");
        m.Sql("UPDATE PublishPreferences SET Windows='' WHERE Windows='09:00-11:30,12:00-13:30,17:30-21:30'");
    }
    protected override void Down(MigrationBuilder m) => throw new NotSupportedException("不自动撤销发布设置迁移");
}
