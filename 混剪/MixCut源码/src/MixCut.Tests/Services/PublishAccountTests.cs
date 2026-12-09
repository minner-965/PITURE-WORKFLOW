using System.IO;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services;

public sealed class PublishingFixture : IAsyncDisposable, IDbContextFactory<PublishingDb>
{
    public DirectoryInfo Folder { get; } = Directory.CreateTempSubdirectory("mixcut-publishing-");
    public string Connection => new SqliteConnectionStringBuilder { DataSource = Path.Combine(Folder.FullName, "legacy.sqlite"), Pooling = false }.ToString();
    public PublishingDb CreateDbContext() => new(new DbContextOptionsBuilder<PublishingDb>().UseSqlite(Connection,
        s => s.MigrationsHistoryTable("__MixCutPublishingMigrations")).Options);
    public async Task Initialize()
    {
        using var c = new SqliteConnection(Connection);
        await c.OpenAsync();
        using var cmd = c.CreateCommand();
        cmd.CommandText = "CREATE TABLE LegacyProjects(Id INTEGER PRIMARY KEY); INSERT INTO LegacyProjects VALUES(9);";
        await cmd.ExecuteNonQueryAsync();
        await using var db = CreateDbContext();
        await db.Database.MigrateAsync();
    }
    public AccountService Accounts => new(this, new SidecarService(Path.Combine(Folder.FullName, "sidecar"), Folder.FullName));
    public ValueTask DisposeAsync()
    {
        Folder.Delete(recursive: true);
        return ValueTask.CompletedTask;
    }
}

public class PublishAccountTests
{
    [Fact]
    public async Task MigrationPreservesLegacyDataAndAccountSurvivesReopen()
    {
        await using var fixture = new PublishingFixture();
        await fixture.Initialize();
        var a = new PublishAccount { Platform = "抖音", Name = "工厂测试", Stage = "老号", Group = "试用", Note = "两班", Paused = true };
        await fixture.Accounts.SaveAsync(a);
        var stored = Assert.Single(await fixture.Accounts.ListAsync());
        Assert.Equal(a.Id, stored.Id); Assert.Null(stored.DailyLimit); Assert.True(stored.Paused);
        await fixture.Accounts.SetCheckTimeAsync("09:15");
        Assert.Equal("09:15", (await fixture.Accounts.GetPreferencesAsync()).CheckTime);
        await using var db = fixture.CreateDbContext();
        await db.Database.MigrateAsync();
        Assert.Equal(9, await db.Database.SqlQueryRaw<int>("SELECT Id AS Value FROM LegacyProjects").SingleAsync());
        await fixture.Accounts.DeleteAsync(a.Id);
        Assert.Empty(await fixture.Accounts.ListAsync());
    }

    [Theory]
    [InlineData("09:00-11:30,12:00-13:30,17:30-21:30", 180, "", 0)]
    [InlineData("10:00-11:00", 45, "10:00-11:00", 45)]
    public async Task PolicyMigrationReplacesOnlyLegacyDefaults(string oldWindows, int oldGap, string expectedWindows, int expectedGap)
    {
        await using var f = new PublishingFixture();
        await using (var db = f.CreateDbContext())
        {
            var migrator=db.GetService<IMigrator>();
            await migrator.MigrateAsync("20261202000100_PipelinePublication");
            await db.Database.ExecuteSqlInterpolatedAsync($"UPDATE PublishPreferences SET Windows={oldWindows}, GapMinutes={oldGap}");
            await migrator.MigrateAsync();
        }
        await using var check=f.CreateDbContext(); var prefs=await check.Preferences.SingleAsync();
        Assert.Equal(expectedWindows,prefs.Windows); Assert.Equal(expectedGap,prefs.GapMinutes); Assert.Null(prefs.DailyLimit);
        Assert.Equal(1,prefs.AccountsPerPlatform); Assert.True(prefs.DeclareAiDouyin && prefs.DeclareAiXiaohongshu && prefs.DeclareAiChannels);
    }

    [Fact]
    public async Task CsvImportHandlesQuotesDuplicatesAndRollsBackInvalidFile()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        string csv = Path.Combine(f.Folder.FullName, "accounts.csv");
        await File.WriteAllTextAsync(csv, "平台,账号名,阶段,分组\n小红书,\"A,B\",白号,一期\n视频号,报告,老号,一期\n");
        Assert.Equal((2, 0), await f.Accounts.ImportAsync(csv));
        Assert.Equal((0, 2), await f.Accounts.ImportAsync(csv));
        await File.WriteAllTextAsync(csv, "平台,账号名,阶段,分组\n抖音,valid,老号,test\n???平台,无效,白号,test\n");
        await Assert.ThrowsAsync<ArgumentException>(() => f.Accounts.ImportAsync(csv));
        Assert.Equal(2, (await f.Accounts.ListAsync()).Count);
    }

    [Fact]
    public async Task InfrastructureFailureDoesNotExpireAValidLogin()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var account = new PublishAccount { Platform = "channels", Name = "测试", LoginStatus = "ok", LastLoginAt = DateTime.Now };
        await f.Accounts.SaveAsync(account);
        var reply = await f.Accounts.AuthenticateAsync(account.Id, false, default);
        Assert.False(reply.Ok); Assert.Null(reply.LoggedIn);
        Assert.Equal("ok", Assert.Single(await f.Accounts.ListAsync()).LoginStatus);
    }
}
