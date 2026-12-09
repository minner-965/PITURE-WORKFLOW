using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Publishing;
using Xunit;
namespace MixCut.Tests.Services;

public class PublishIdentityTests
{
    private sealed class ReplyTransport(string uid, string name) : IPublishTransport
    {
        public List<string[]> Commands { get; } = [];
        public Task<PublishingReply> ExecuteAsync(IReadOnlyList<string> command, TimeSpan timeout, IProgress<string>? log, CancellationToken token)
        {
            Commands.Add(command.ToArray());
            return Task.FromResult(new PublishingReply(true, JsonSerializer.SerializeToElement(new { logged_in = true, platform_user_id = uid, display_name = name }), ""));
        }
    }
    [Fact]
    public async Task ExistingSessionBindsOnceThenRejectsChangedIdentity()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var account = new PublishAccount { Platform = "douyin", Name = "测试账号" }; await f.Accounts.SaveAsync(account);
        var good = new ReplyTransport("stable-1", "测试账号");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), good);
        Assert.True((await service.AuthenticateAsync(account.Id, false, default)).Ok);
        Assert.Equal("stable-1", (await f.Accounts.ListAsync()).Single().PlatformUserId);
        var wrong = new ReplyTransport("stable-2", "测试账号");
        service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), wrong);
        Assert.False((await service.AuthenticateAsync(account.Id, false, default)).Ok);
        var after = Assert.Single(await f.Accounts.ListAsync());
        Assert.Equal("stable-1", after.PlatformUserId); Assert.Equal("expired", after.LoginStatus);
        Assert.Contains("--expected-user-id", wrong.Commands.Single());
    }
    [Fact]
    public async Task UnverifiedLegacyAliasAndDuplicateIdDoNotBind()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var existing = new PublishAccount { Platform = "douyin", Name = "原账号", PlatformUserId = "stable-1" };
        var second = new PublishAccount { Platform = "douyin", Name = "旧别名" };
        await f.Accounts.SaveAsync(existing); await f.Accounts.SaveAsync(second);
        var transport = new ReplyTransport("stable-1", "旧别名");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), transport);
        Assert.False((await service.AuthenticateAsync(second.Id, false, default)).Ok);
        await using var db = f.CreateDbContext();
        Assert.Null((await db.Accounts.SingleAsync(a => a.Id == second.Id)).PlatformUserId);
        Assert.Equal("stable-1", (await db.Accounts.SingleAsync(a => a.Id == existing.Id)).PlatformUserId);
    }

    private sealed class StagedTransport(string uid, string? nickname = null, string? handle = null, string? avatar = null) : IPublishTransport
    {
        public List<string[]> Commands { get; } = [];
        public Task<PublishingReply> ExecuteAsync(IReadOnlyList<string> command, TimeSpan timeout, IProgress<string>? log, CancellationToken token)
        {
            Commands.Add(command.ToArray());
            var data = JsonSerializer.SerializeToElement(new { logged_in = true, platform_user_id = uid,
                display_name = nickname, handle, avatar_url = avatar, staged_session = "qr-0123456789abcdef0123456789abcdef" });
            return Task.FromResult(new PublishingReply(true, data, ""));
        }
    }
    [Fact]
    public async Task WrongAccountScanRenewsMatchingAccountAndPreservesOriginal()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var first = new PublishAccount { Platform = "douyin", Name = "原账号", PlatformUserId = "uid-1", LoginStatus = "ok" };
        var second = new PublishAccount { Platform = "douyin", Name = "另一个", PlatformUserId = "uid-2", LoginStatus = "expired" };
        await f.Accounts.SaveAsync(first); await f.Accounts.SaveAsync(second);
        var transport = new StagedTransport("uid-2", "昵称", "handle", "https://p3.douyinpic.com/avatar.png");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), transport);
        var reply = await service.AuthenticateAsync(first.Id, true, default);
        Assert.True(reply.Ok); Assert.Equal(second.Id.ToString(), reply.Text("account_id"));
        var commit = Assert.Single(transport.Commands, c => c[0] == "commit-login");
        Assert.Contains(second.Id.ToString("N"), commit); Assert.DoesNotContain(first.Id.ToString("N"), commit);
        await using var db = f.CreateDbContext();
        var a = await db.Accounts.SingleAsync(x => x.Id == first.Id); var b = await db.Accounts.SingleAsync(x => x.Id == second.Id);
        Assert.Equal("uid-1", a.PlatformUserId); Assert.Equal("ok", a.LoginStatus);
        Assert.Equal("uid-2", b.PlatformUserId); Assert.Equal("昵称", b.PlatformNickname); Assert.Equal("handle", b.PlatformHandle);
        Assert.Equal("https://p3.douyinpic.com/avatar.png", b.AvatarUrl); Assert.Equal("ok", b.LoginStatus);
    }
    [Fact]
    public async Task NewScanWithExistingIdentityRenewsItWithoutExtraAccount()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var existing = new PublishAccount { Platform = "xiaohongshu", Name = "已有", PlatformUserId = "uid-2" };
        var placeholder = new PublishAccount { Platform = "xiaohongshu", Name = "待扫码-12345678" };
        await f.Accounts.SaveAsync(existing); await f.Accounts.SaveAsync(placeholder);
        var transport = new StagedTransport("uid-2");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), transport);
        Assert.True((await service.AuthenticateAsync(placeholder.Id, true, default)).Ok);
        var row = Assert.Single(await f.Accounts.ListAsync()); Assert.Equal(existing.Id, row.Id);
        Assert.Equal("未识别", row.NicknameText); Assert.Equal("未识别", row.HandleText);
        var commit = Assert.Single(transport.Commands, c => c[0] == "commit-login"); Assert.Contains(existing.Id.ToString("N"), commit);
    }
    [Fact]
    public async Task NewIdentityWithMissingFieldsRemainsUsableAndPrivateAvatarIsRejected()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var placeholder = new PublishAccount { Platform = "douyin", Name = "待扫码-12345678" }; await f.Accounts.SaveAsync(placeholder);
        var transport = new StagedTransport("new-id", null, null, "https://127.0.0.1/avatar");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), transport);
        Assert.True((await service.AuthenticateAsync(placeholder.Id, true, default)).Ok);
        var row = Assert.Single(await f.Accounts.ListAsync()); Assert.Equal("new-id", row.PlatformUserId);
        Assert.Equal("未识别", row.NicknameText); Assert.Equal("未识别", row.HandleText); Assert.Null(row.AvatarUrl);
    }

    [Fact]
    public async Task DifferentNewIdentityCreatesNewAccountWithoutChangingOriginal()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var original = new PublishAccount { Platform = "douyin", Name = "原账号", PlatformUserId = "old-id", Note = "原备注", LoginStatus = "ok" };
        await f.Accounts.SaveAsync(original);
        var transport = new StagedTransport("new-id", "新账号", "new-handle");
        var service = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), transport);
        var reply = await service.AuthenticateAsync(original.Id, true, default); Assert.True(reply.Ok);
        var rows = await f.Accounts.ListAsync(); Assert.Equal(2, rows.Count);
        var old = rows.Single(x => x.Id == original.Id); var added = rows.Single(x => x.Id != original.Id);
        Assert.Equal("old-id", old.PlatformUserId); Assert.Equal("原备注", old.Note); Assert.Equal("ok", old.LoginStatus);
        Assert.Equal("new-id", added.PlatformUserId); Assert.Equal("新账号", added.PlatformNickname);
        Assert.Contains(added.Id.ToString("N"), Assert.Single(transport.Commands, c => c[0] == "commit-login"));
    }
}
