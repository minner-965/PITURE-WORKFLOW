using System.IO;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Publishing;
using Xunit;
namespace MixCut.Tests.Services;

public class PublishQueueTests
{
    private static readonly DateTime Day = new(2027, 2, 8);
    private const string Windows = "09:00-11:30,12:00-13:30,17:30-21:30";

    [Theory]
    [InlineData("douyin", "https://creator.douyin.com/creator-micro/work-management/work-detail/7713091889754279222", true)]
    [InlineData("douyin", "https://creator.douyin.com/creator-micro/content/manage", false)]
    [InlineData("douyin", "https://www.douyin.com.example.org/video/123", false)]
    [InlineData("xiaohongshu", "https://xhslink.cn/o/abc", true)]
    [InlineData("channels", "https://weixin.qq.com/sph/abc", true)]
    [InlineData("channels", "https://www.douyin.com/video/123", false)]
    public void LookupAcceptsLinksFromTheSelectedPlatform(string platform, string link, bool accepted) =>
        Assert.Equal(accepted, AccountService.IsPlatformLink(platform, new Uri(link)));

    private sealed class TestClock : TimeProvider
    {
        public DateTime Utc { get; set; } = Day.AddHours(9);
        public override DateTimeOffset GetUtcNow() => new(DateTime.SpecifyKind(Utc, DateTimeKind.Utc));
        public override TimeZoneInfo LocalTimeZone => TimeZoneInfo.Utc;
    }
    private sealed class PlatformDouble : IPublishTransport
    {
        public bool LoggedIn { get; set; } = true;
        public bool Fails { get; set; }
        public bool ReturnsReceipt { get; set; } = true;
        public int Checks { get; private set; }
        public int Uploads { get; private set; }
        public string PendingPhase { get; set; } = "";
        public bool Submitted { get; set; }
        public bool ForegroundGate { get; set; }
        public List<IReadOnlyList<string>> Commands { get; } = [];
        public List<TimeSpan> Timeouts { get; } = [];
        public List<bool> DirectConnections { get; } = [];
        public Task<PublishingReply> ExecuteAsync(IReadOnlyList<string> args, TimeSpan timeout, IProgress<string>? log, CancellationToken token)
        {
            Commands.Add(args.ToArray()); Timeouts.Add(timeout);
            DirectConnections.Add(args.Contains("--direct"));
            if (args[0] == "check")
            {
                Checks++;
                if (PendingPhase == "account_check") return Task.FromResult(new PublishingReply(false,JsonSerializer.SerializeToElement(new { verification_pending=true, verification_phase=PendingPhase, logged_in=false }),"等待验证"));
                return Task.FromResult(new PublishingReply(LoggedIn,
                    JsonSerializer.SerializeToElement(new { logged_in = LoggedIn, platform_user_id = args.Contains("--expected-user-id") ? args[args.ToList().IndexOf("--expected-user-id") + 1] : "test-id", display_name = "测试" }), LoggedIn ? "" : "需要扫码"));
            }
            Assert.Equal("upload", args[0]); Uploads++;
            if (ForegroundGate && !args.Contains("--foreground")) return Task.FromResult(new PublishingReply(false,
                JsonSerializer.SerializeToElement(new { foreground_required=true, submit_attempted=false }),"需要验证"));
            if (PendingPhase is "upload" or "form" or "submit") {
                log?.Report("EVENT {\"stage\":\"captcha_required\",\"detail\":\"form\"}");
                return Task.FromResult(new PublishingReply(false,JsonSerializer.SerializeToElement(new { verification_pending=true, verification_phase=PendingPhase, submit_attempted=Submitted }),"等待验证"));
            }
            if (args.Contains("--prepare-only")) {
                log?.Report("EVENT {\"stage\":\"填写\",\"elapsed_ms\":123}");
                return Task.FromResult(new PublishingReply(true, JsonSerializer.SerializeToElement(new {prepared=true,published=false}), ""));
            }
            log?.Report("EVENT sms_required");
            if (Fails)
            {
                string shot = args[args.ToList().IndexOf("--screenshot") + 1];
                File.WriteAllBytes(shot, [0, 1, 2]);
                return Task.FromResult(new PublishingReply(false, JsonSerializer.SerializeToElement(new { screenshot = shot, account_abnormal = true }), "测试平台错误"));
            }
            return Task.FromResult(new PublishingReply(true, JsonSerializer.SerializeToElement(new { published = ReturnsReceipt, post_url = "https://www.douyin.com/video/123" }), ""));
        }
    }
    private static PublishRunner Runner(PublishingFixture f, PlatformDouble platform, TestClock clock) =>
        new(f, new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), platform), platform, clock, f.Folder.FullName);
    private static async Task<List<PublishMedia>> Films(PublishingFixture f, int count)
    {
        var list = new List<PublishMedia>();
        for (int i = 1; i <= count; i++)
        {
            string file = Path.Combine(f.Folder.FullName, $"成片{i:00}.mp4");
            await File.WriteAllBytesAsync(file, [(byte)i, 0, 2]); list.Add(new(file, "同一爆款模板"));
        }
        return list;
    }
    private static async Task<PublishAccount> Add(PublishingFixture f, string platform, string name)
    {
        var a = new PublishAccount { Name = name, Platform = platform, PlatformUserId = platform == "channels" ? null : "test-" + name, LoginStatus = "ok", LastLoginAt = Day };
        await f.Accounts.SaveAsync(a); return a;
    }

    [Fact]
    public async Task FactoryWithoutCurrentVoiceEvidenceCannotConfirmOrUploadEvenIfAlreadyQueued()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var queue = new PublishQueue(f); await Add(f, "douyin", "测试");
        var film = (await Films(f, 1))[0] with { ContentType = "factory" };
        await queue.ImportAsync([film], ["douyin"], "{标题}", "", "");
        var id = (await queue.ListAsync()).Single().Id;
        await queue.PlanAsync([id], Day, Day, Windows, 180, Day);
        await Assert.ThrowsAsync<InvalidOperationException>(() => queue.ConfirmAsync([id], Day));
        await using (var db = f.CreateDbContext())
        {
            var task = await db.Tasks.SingleAsync(t => t.Id == id);
            task.Status = "confirmed"; task.ConfirmedAt = Day; await db.SaveChangesAsync();
        }
        var platform = new PlatformDouble();
        await Runner(f, platform, new()).RunOneAsync(default);
        Assert.Equal(0, platform.Uploads);
        Assert.Equal("failed", (await queue.ListAsync()).Single().Status);
    }

    [Fact]
    public async Task FifteenFilmsByTwoPlatformsAreDraftUntilConfirmedAndRollBackConflictingEdits()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var q = new PublishQueue(f);
        foreach (var p in new[] { "douyin", "xiaohongshu" }) for (int i = 0; i < 8; i++) await Add(f, p, "测试" + i);
        var media = await Films(f, 15);
        Assert.Equal((30, 0), await q.ImportAsync(media, ["douyin", "xiaohongshu"], "{平台}-{序号}-{标题}", "", "工厂"));
        Assert.Equal((0, 30), await q.ImportAsync(media, ["douyin", "xiaohongshu"], "{标题}", "", ""));
        var rows = await q.ListAsync(); var ids = rows.Select(t => t.Id).ToArray();
        Assert.All(rows, t => { Assert.Equal("draft", t.Status); Assert.Null(t.ConfirmedAt); });
        var plan = await q.PlanAsync(ids, Day, Day.AddDays(6), Windows, 180, Day);
        Assert.Equal(30, plan.Count(p => p.Time.HasValue)); rows = await q.ListAsync();
        var accounts = await f.Accounts.ListAsync();
        foreach (var t in rows) Assert.Null(PublishScheduler.Conflict(t, accounts.Single(a => a.Id == t.AccountId), t.ScheduledAt!.Value, rows,
            ScheduleOptions.Parse(Windows, 180)));
        var admin = rows[0];
        await Assert.ThrowsAsync<ArgumentException>(() => q.EditAsync(admin.Id, admin.AccountId!.Value, Day.AddHours(3), "改", "", "", Day));
        var runner = Runner(f, new(), new());
        Assert.False(await runner.RunOneAsync(default));
        await q.ConfirmAsync(ids, Day); Assert.All(await q.ListAsync(), t => Assert.Equal("confirmed", t.Status));
        await q.WithdrawAsync([admin.Id]);
        Assert.Equal("withdrawn", (await q.ListAsync()).Single(t => t.Id == admin.Id).Status);
    }

    [Fact]
    public async Task WorkerChecksLoginNotifiesSmsAndPersistsReceiptExactlyOnce()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var q = new PublishQueue(f); var a = await Add(f, "douyin", "测试"); var media = await Films(f, 1);
        await q.ImportAsync(media, ["douyin"], "{标题}", "", ""); var id = (await q.ListAsync()).Single().Id;
        await q.PlanAsync([id], Day, Day, Windows, 180, Day); await q.ConfirmAsync([id], Day);
        var mock = new PlatformDouble(); var runner = Runner(f, mock, new()); var notices = new List<string>();
        runner.Notice += notices.Add;
        var concurrent = await Task.WhenAll(runner.RunOneAsync(default), runner.RunOneAsync(default));
        Assert.Single(concurrent, v => v); Assert.False(await runner.RunOneAsync(default)); Assert.Equal(1, mock.Uploads);
        var t = (await q.ListAsync()).Single(); Assert.Equal("published", t.Status); Assert.NotEmpty(t.PostUrl);
        Assert.NotNull(t.PublishedAt); Assert.Contains(notices, n => n.Contains("验证码"));
    }

    [Theory]
    [InlineData("douyin", "行业第一", "核对交期", "标题")]
    [InlineData("channels", "核对交期", "保证有效", "描述")]
    [InlineData("douyin", "样品规格", "支持１００％", "描述")]
    public async Task BlockWordKeepsWholeBatchInDraftUntilEdited(string platform, string title, string desc, string field)
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var queue = new PublishQueue(f); var account = await Add(f, platform, "测试号");
        var media = await Films(f, 2);
        await queue.ImportAsync(media, [platform], "{标题}", "", "");
        var ids = (await queue.ListAsync()).Select(t => t.Id).ToArray();
        await queue.PlanAsync(ids, Day, Day.AddDays(1), Windows, 180, Day);
        var changed = (await queue.ListAsync()).Single(t => t.Id == ids[1]);
        await queue.EditAsync(changed.Id, account.Id, changed.ScheduledAt!.Value, title, desc, "", Day);
        var ex = await Assert.ThrowsAsync<InvalidOperationException>(() => queue.ConfirmAsync(ids, Day));
        Assert.Contains(field, ex.Message);
        Assert.All(await queue.ListAsync(), t => { Assert.Equal("draft", t.Status); Assert.Null(t.ConfirmedAt); });
        await queue.EditAsync(changed.Id, account.Id, changed.ScheduledAt.Value, "核对交期", "改善包装", "", Day);
        await queue.ConfirmAsync(ids, Day);
        Assert.All(await queue.ListAsync(), t => Assert.Equal("confirmed", t.Status));
    }

    [Fact]
    public async Task CustomDictionaryIsLoadedAgainAfterSaveAndRejectsInvalidData()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var file = Path.Combine(f.Folder.FullName, "词库.json");
        await File.WriteAllTextAsync(file, """{"categories":[{"name":"测试类","level":"block","words":["指定词"]}]}""");
        var blocked = PublishCompliance.LoadBlocked(file);
        Assert.Throws<InvalidOperationException>(() => PublishCompliance.CheckField("标题", "包含指定词", blocked));
        await File.WriteAllTextAsync(file, """{"categories":[{"name":"测试类","level":"warn","words":["指定词"]}]}""");
        PublishCompliance.CheckField("标题", "包含指定词", PublishCompliance.LoadBlocked(file));
        await File.WriteAllTextAsync(file, "{");
        Assert.Throws<InvalidOperationException>(() => PublishCompliance.LoadBlocked(file));
    }

    [Theory]
    [InlineData("douyin", true)]
    [InlineData("douyin", false)]
    [InlineData("xiaohongshu", false)]
    public async Task NetworkChoiceAppliesToThisTasksLoginCheckAndUpload(string service, bool direct)
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var queue = new PublishQueue(f);
        var account = await Add(f, service, "排期测试");
        await queue.ImportAsync(await Films(f, 2), [service], "{标题}", "", "");
        var rows = await queue.ListAsync();
        var edit = rows[0];
        Assert.All(rows, t => Assert.False(t.DirectConnection));
        if (service != "douyin")
            await Assert.ThrowsAsync<ArgumentException>(() => queue.EditAsync(edit.Id, account.Id,
                Day.AddHours(9), edit.Title, "", "", Day, true));
        await queue.EditAsync(edit.Id, account.Id, Day.AddHours(9), edit.Title, "", "", Day, direct);
        await queue.EditAsync(edit.Id, account.Id, Day.AddHours(9), edit.Title, "", "", Day);
        await queue.ConfirmAsync([edit.Id], Day);
        var platform = new PlatformDouble();
        Assert.True(await Runner(f, platform, new()).RunOneAsync(default));
        Assert.Equal(new[] { direct, direct }, platform.DirectConnections);
        Assert.False((await queue.ListAsync()).Single(t => t.Id != edit.Id).DirectConnection);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task FailureRequiresHumanReconfirmationAndTwoFailuresPauseAccount(bool credentialExpired)
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var q = new PublishQueue(f); var a = await Add(f, "douyin", "测试");
        var media = (await Films(f, 2)).Select(m => m with { BatchKey = "" }).ToList();
        await q.ImportAsync(media, ["douyin"], "{标题}", "", ""); var ids = (await q.ListAsync()).Select(t => t.Id).ToArray();
        await q.PlanAsync(ids, Day, Day, Windows, 180, Day); await q.ConfirmAsync(ids, Day);
        var mock = new PlatformDouble { LoggedIn = !credentialExpired, Fails = true };
        var clock = new TestClock(); var runner = Runner(f, mock, clock);
        Assert.True(await runner.RunOneAsync(default)); Assert.False(await runner.RunOneAsync(default));
        clock.Utc = Day.AddHours(13); Assert.Equal(!credentialExpired, await runner.RunOneAsync(default));
        Assert.False(await runner.RunOneAsync(default));
        var current = Assert.Single(await f.Accounts.ListAsync());
        Assert.Equal(credentialExpired ? 0 : 2, current.ConsecutiveFailures);
        Assert.Equal(!credentialExpired, current.Paused);
        Assert.All(await q.ListAsync(), t =>
        {
            Assert.Equal(credentialExpired ? "confirmed" : "failed", t.Status);
            if (!credentialExpired) Assert.Equal("测试平台错误", t.Error);
            if (!credentialExpired) Assert.True(File.Exists(t.Screenshot));
        });
        Assert.Equal(credentialExpired ? 0 : 2, mock.Uploads);
    }

    [Fact]
    public async Task PrepareOnlyChecksIdentityAndHashWithoutPublishing()
    {
        await using var f=new PublishingFixture(); await f.Initialize();
        var account=await Add(f,"douyin","准备"); var q=new PublishQueue(f);
        await q.ImportAsync(await Films(f,1),["douyin"],"{标题}","","");
        var task=Assert.Single(await q.ListAsync());
        await q.PlanAsync([task.Id],Day,Day,Windows,180,Day);
        task=Assert.Single(await q.ListAsync());
        var fake=new PlatformDouble(); var runner=Runner(f,fake,new());
        await Assert.ThrowsAsync<InvalidOperationException>(()=>runner.PrepareOnlyAsync(task.Id,account.Id,new string('0',64),default));
        var reply=await runner.PrepareOnlyAsync(task.Id,account.Id,task.VideoSha256,default);
        Assert.True(reply.Ok); Assert.False(reply.Data.GetProperty("published").GetBoolean());
        Assert.Equal("draft",Assert.Single(await q.ListAsync()).Status);
        Assert.True(File.Exists(Path.Combine(f.Folder.FullName,$"{task.Id:N}-prepare.json")));
        Assert.True(File.Exists(Path.Combine(f.Folder.FullName,$"{task.Id:N}-progress.jsonl")));
        var waiting=await runner.PrepareOnlyAsync(task.Id,account.Id,task.VideoSha256,default);
        Assert.True(waiting.Data.GetProperty("waiting").GetBoolean()); Assert.Equal(1,fake.Uploads);
        var command=fake.Commands.Single(c=>c[0]=="upload");
        Assert.DoesNotContain("--task-id",command);
        await q.SetAutoPublishAsync(true);
        await Assert.ThrowsAsync<InvalidOperationException>(()=>runner.PrepareOnlyAsync(task.Id,account.Id,task.VideoSha256,default));
    }

    [Theory]
    [InlineData("account_check",false,"verification_pending")]
    [InlineData("form",false,"verification_pending")]
    [InlineData("submit",true,"submitted_pending")]
    public async Task VerificationWaitKeepsAccountAndSubmissionPrecedence(string phase,bool submitted,string state)
    {
        await using var f=new PublishingFixture(); await f.Initialize();
        var q=new PublishQueue(f); var account=await Add(f,"douyin","验证测试");
        await q.ImportAsync(await Films(f,1),["douyin"],"{标题}","",""); var task=Assert.Single(await q.ListAsync());
        await q.PlanAsync([task.Id],Day,Day,Windows,180,Day); await q.ConfirmAsync([task.Id],Day);
        var fake=new PlatformDouble { PendingPhase=phase, Submitted=submitted }; var runner=Runner(f,fake,new());
        var notices=new List<string>(); runner.Notice+=notices.Add;
        Assert.True(await runner.RunOneAsync(default)); Assert.False(await runner.RunOneAsync(default));
        var saved=Assert.Single(await q.ListAsync()); Assert.Equal(state,saved.Status);
        var owner=Assert.Single(await f.Accounts.ListAsync()); Assert.Equal("ok",owner.LoginStatus); Assert.Equal(0,owner.ConsecutiveFailures);
        if (phase!="account_check") {
            var command=Assert.Single(fake.Commands,c=>c[0]=="upload");
            Assert.DoesNotContain("--task-id",command);
            Assert.Contains(notices,n=>n.Contains("验证"));
        }
        Assert.Equal(TimeSpan.FromSeconds(90),fake.Timeouts.First());
    }

    [Fact]
    public async Task DouyinLegacyForegroundGateDoesNotOpenAWindowOrRetryUpload()
    {
        await using var f=new PublishingFixture(); await f.Initialize();
        var q=new PublishQueue(f); await Add(f,"douyin","旧组件");
        await q.ImportAsync(await Films(f,1),["douyin"],"{标题}","",""); var task=Assert.Single(await q.ListAsync());
        await q.PlanAsync([task.Id],Day,Day,Windows,180,Day); await q.ConfirmAsync([task.Id],Day);
        var fake=new PlatformDouble { ForegroundGate=true }; var runner=Runner(f,fake,new());
        Assert.True(await runner.RunOneAsync(default)); Assert.Equal(1,fake.Uploads);
        Assert.DoesNotContain(fake.Commands,c=>c.Contains("--foreground"));
        Assert.Equal("verification_pending",Assert.Single(await q.ListAsync()).Status);
    }

    [Fact]
    public async Task PendingReconciliationRequiresExactAccountTitleAndFirstPartyId()
    {
        await using var f=new PublishingFixture(); await f.Initialize();
        var a=await Add(f,"douyin","核对"); var q=new PublishQueue(f);
        var task=new PublishTask {AccountId=a.Id,Platform=a.Platform,Status="submitted_pending",Title="核对标题",VideoSha256=new string('c',64),UploadEvidence="{\"submit_clicked\":true}"};
        await using(var db=f.CreateDbContext()) {db.Tasks.Add(task);await db.SaveChangesAsync();}
        var bad=JsonSerializer.SerializeToElement(new {status="found",title=task.Title,platform_user_id=a.PlatformUserId,work_id="1234567890123456789",post_url="https://evil.example/video/1234567890123456789"});
        await Assert.ThrowsAsync<InvalidOperationException>(()=>q.ReconcilePublishedAsync(task.Id,a.Id,task.VideoSha256,bad));
        var good=JsonSerializer.SerializeToElement(new {status="found",title=task.Title,platform_user_id=a.PlatformUserId,work_id="1234567890123456789",post_url="https://www.douyin.com/video/1234567890123456789",created_at=1796371937L});
        await q.ReconcilePublishedAsync(task.Id,a.Id,task.VideoSha256,good);
        var saved=Assert.Single(await q.ListAsync());Assert.Equal("published",saved.Status);Assert.Contains("submit_clicked",saved.UploadEvidence);
        Assert.Equal(DateTimeOffset.FromUnixTimeSeconds(1796371937).LocalDateTime,saved.PublishedAt);
        using var evidence=JsonDocument.Parse(saved.UploadEvidence);
        Assert.Equal("1234567890123456789",evidence.RootElement.GetProperty("work_id").GetString());
    }

    [Fact]
    public async Task ReplanNeverMovesUploadingOrUncertainTasks()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var a = await Add(f, "douyin", "甲"); var b = await Add(f, "douyin", "乙");
        var uploading = new PublishTask { AccountId=a.Id, Platform=a.Platform, Status="publishing", AutoImported=true, VideoSha256=new string('a',64), StartedAt=Day };
        var uncertain = new PublishTask { AccountId=a.Id, Platform=a.Platform, Status="failed", AutoImported=true, VideoSha256=new string('b',64), Error="平台结果待核对" };
        await using (var db=f.CreateDbContext()) { db.Tasks.AddRange(uploading,uncertain); await db.SaveChangesAsync(); }
        var q = new PublishQueue(f); await q.ReplanAutoAsync(Day);
        var rows=await q.ListAsync();
        Assert.Equal(a.Id,rows.Single(t=>t.Id==uploading.Id).AccountId);
        Assert.Equal("publishing",rows.Single(t=>t.Id==uploading.Id).Status);
        Assert.Equal(a.Id,rows.Single(t=>t.Id==uncertain.Id).AccountId);
        Assert.Equal("failed",rows.Single(t=>t.Id==uncertain.Id).Status);
    }

    [Fact]
    public async Task DailyAccountCheckRunsOnceAfterConfiguredTimeAndKeepsLastScan()
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        await Add(f, "channels", "过期测试");
        var platform = new PlatformDouble { LoggedIn = false };
        var accounts = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), platform);
        await accounts.SetCheckTimeAsync("10:00");

        Assert.Null(await accounts.DailyCheckAsync(Day.AddHours(9), default));
        Assert.Equal(0, platform.Checks);
        var issues = await accounts.DailyCheckAsync(Day.AddHours(10), default);
        Assert.Contains("过期测试", Assert.Single(issues!));
        Assert.Equal("expired", Assert.Single(await accounts.ListAsync()).LoginStatus);
        Assert.Null(await accounts.DailyCheckAsync(Day.AddHours(11), default));
        Assert.Equal(1, platform.Checks);

        platform.LoggedIn = true;
        Assert.Empty((await accounts.DailyCheckAsync(Day.AddDays(1).AddHours(10), default))!);
        var current = Assert.Single(await accounts.ListAsync());
        Assert.Equal("ok", current.LoginStatus);
        Assert.Equal(Day, current.LastLoginAt);
        Assert.Equal(2, platform.Checks);
    }

    [Fact]
    public async Task BackgroundChecksAreThrottledPerAccountButManualCheckIsImmediate()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var a = await Add(f, "channels", "甲"); var b = await Add(f, "channels", "乙");
        var platform = new PlatformDouble();
        var accounts = new AccountService(f, new SidecarService(f.Folder.FullName, f.Folder.FullName), platform);
        await accounts.SetCadenceAsync(60, 24);
        await using (var db = f.CreateDbContext())
        {
            var row = await db.Accounts.SingleAsync(x => x.Id == a.Id);
            row.LastBackgroundCheckAt = Day.AddHours(9); await db.SaveChangesAsync();
        }
        Assert.Empty((await accounts.DailyCheckAsync(Day.AddHours(10), default))!);
        Assert.Equal(1, platform.Checks);
        await accounts.AuthenticateAsync(a.Id, false, default);
        Assert.Equal(2, platform.Checks);
        Assert.Null(await accounts.DailyCheckAsync(Day.AddHours(11), default));
        Assert.Equal(2, platform.Checks);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ChangedFileOrUnconfirmedPlatformReplyCannotBeMarkedPublished(bool changeFile)
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        await Add(f, "douyin", "成片确认测试");
        var q = new PublishQueue(f);
        var media = await Films(f, 1);
        await q.ImportAsync(media, ["douyin"], "{标题}", "", "");
        var id = Assert.Single(await q.ListAsync()).Id;
        await q.PlanAsync([id], Day, Day, Windows, 180, Day);
        await q.ConfirmAsync([id], Day);
        if (changeFile) await File.WriteAllBytesAsync(media[0].File, [9, 8, 7]);

        var platform = new PlatformDouble { ReturnsReceipt = false };
        var runner = Runner(f, platform, new());
        Assert.True(await runner.RunOneAsync(default));
        Assert.False(await runner.RunOneAsync(default));
        var task = Assert.Single(await q.ListAsync());
        Assert.Equal("failed", task.Status);
        Assert.Contains(changeFile ? "成片内容已变更" : "未返回发布确认", task.Error);
        Assert.Null(task.PublishedAt);
        Assert.Empty(task.PostUrl);
        Assert.Equal(changeFile ? 0 : 1, platform.Uploads);
    }

    [Fact]
    public async Task RestartRecoversInterruptedPublishingWithoutResending()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var a = await Add(f, "channels", "视频号");
        await using (var db = f.CreateDbContext())
        { db.Tasks.Add(new() { AccountId = a.Id, Platform = a.Platform, Status = "publishing", StartedAt = Day }); await db.SaveChangesAsync(); }
        var mock = new PlatformDouble(); var runner = Runner(f, mock, new());
        await runner.RecoverAsync(default); await runner.RecoverAsync(default);
        var t = Assert.Single(await new PublishQueue(f).ListAsync());
        Assert.Equal("failed", t.Status); Assert.Equal("程序中断", t.Error);
        Assert.False(await runner.RunOneAsync(default)); Assert.Equal(0, mock.Uploads);
        Assert.Equal(0, (await f.Accounts.ListAsync()).Single().ConsecutiveFailures);
    }
    [Fact]
    public async Task RestartRecoversARecordedSubmitClickAndRefusesRetry()
    {
        await using var f = new PublishingFixture();
        await f.Initialize();
        var a = await Add(f, "douyin", "恢复");
        var row = new PublishTask { AccountId = a.Id, Platform = a.Platform, Status = "publishing", StartedAt = Day };
        await using (var db = f.CreateDbContext()) { db.Tasks.Add(row); await db.SaveChangesAsync(); }
        await File.WriteAllTextAsync(Path.Combine(f.Folder.FullName, $"{row.Id:N}-progress.jsonl"),
            JsonSerializer.Serialize(new { at = new DateTimeOffset(DateTime.SpecifyKind(Day.AddSeconds(2), DateTimeKind.Local)), stage = "submit_clicked" }));
        var platform = new PlatformDouble();
        var runner = Runner(f, platform, new());
        await runner.RecoverAsync(default);

        var queue = new PublishQueue(f);
        Assert.Equal("submitted_pending", Assert.Single(await queue.ListAsync()).Status);
        await Assert.ThrowsAsync<InvalidOperationException>(() => queue.RetryFailedAsync(row.Id));
        Assert.False(await runner.RunOneAsync(default));
        Assert.Equal(0, platform.Uploads);
    }

    [Fact]
    public async Task DeleteDraftsRequiresExactIdentityAndNeverDeletesConfirmedHistory()
    {
        await using var f = new PublishingFixture(); await f.Initialize();
        var q = new PublishQueue(f); var media = await Films(f, 2);
        await q.ImportAsync(media, ["douyin"], "{标题}", "", "");
        var rows = await q.ListAsync(); Assert.Equal(2, rows.Count);
        var wrong = rows.ToDictionary(x => x.Id, x => x.VideoSha256);
        wrong[rows[0].Id] = new string('a', 64);
        await Assert.ThrowsAsync<InvalidOperationException>(() => q.DeleteDraftsAsync(wrong));
        Assert.Equal(2, (await q.ListAsync()).Count);
        await using (var db = f.CreateDbContext())
        {
            var row = await db.Tasks.SingleAsync(x => x.Id == rows[0].Id);
            row.StartedAt = Day; await db.SaveChangesAsync();
        }
        var exact = rows.ToDictionary(x => x.Id, x => x.VideoSha256);
        await Assert.ThrowsAsync<InvalidOperationException>(() => q.DeleteDraftsAsync(exact));
        Assert.Equal(2, (await q.ListAsync()).Count);
        Assert.Equal(1, await q.DeleteDraftsAsync(new Dictionary<Guid,string> { [rows[1].Id] = rows[1].VideoSha256 }));
        Assert.Equal(rows[0].Id, Assert.Single(await q.ListAsync()).Id);
    }
    [Fact]
    public async Task AutomaticPolicyReplansOnlyAutomaticTasksAndKeepsDistinctAccounts()
    {
        await using var f=new PublishingFixture(); await f.Initialize(); var q=new PublishQueue(f);
        var a=await Add(f,"douyin","账号甲"); var b=await Add(f,"douyin","账号乙");
        var manual=new PublishTask {Platform="douyin",AccountId=a.Id,VideoSha256=new string('b',64),
            Title="手动计划", Status="draft", ScheduledAt=Day.AddHours(15),AutoImported=false};
        var automatic=new PublishTask {Platform="douyin",VideoSha256=new string('a',64),ContentType="factory",
            Title="已审工厂稿",Description="核对工厂信息",Tags="食品",AutoImported=true,
            PublishTextHash=new string('c',64),SourceApprovalId=new string('d',32)};
        var missing=new PublishTask {Platform="douyin",VideoSha256=new string('e',64),ContentType="article",
            Title="缺少文案凭据",AutoImported=true};
        await using (var db=f.CreateDbContext())
        {
            var prefs=await db.Preferences.SingleAsync();prefs.AutoPublishEnabled=true;
            db.Tasks.AddRange(manual,automatic,missing);await db.SaveChangesAsync();
        }
        await q.SavePolicyAsync(null,0,"",2,true,true,true,Day);
        var rows=await q.ListAsync(); var copies=rows.Where(t=>t.VideoSha256==automatic.VideoSha256).ToList();
        Assert.Equal(2,copies.Count);Assert.All(copies,t=>Assert.Equal("confirmed",t.Status));
        Assert.Equal(2,copies.Select(t=>t.AccountId).Distinct().Count());
        var uncheckedText=rows.Where(t=>t.VideoSha256==missing.VideoSha256).ToList();
        Assert.All(uncheckedText,t=>{ Assert.Equal("draft",t.Status); Assert.Contains("指纹",t.PlanNote); });
        var unchanged=rows.Single(t=>t.Id==manual.Id);Assert.Equal(a.Id,unchanged.AccountId);Assert.Equal(Day.AddHours(15),unchanged.ScheduledAt);
        await q.SavePolicyAsync(2,60,"",1,true,true,true,Day);
        rows=await q.ListAsync();unchanged=rows.Single(t=>t.Id==manual.Id);
        Assert.Equal(a.Id,unchanged.AccountId);Assert.Equal(Day.AddHours(15),unchanged.ScheduledAt);
        Assert.Single(rows, t=>t.VideoSha256==automatic.VideoSha256 && t.Status=="confirmed");
    }

    [Fact]
    public async Task FailureIsNotReplannedUntilExplicitRetry()
    {
        await using var f=new PublishingFixture();await f.Initialize();var q=new PublishQueue(f);
        var a=await Add(f,"douyin","失败重试账号");
        var task=new PublishTask {Platform="douyin",AccountId=a.Id,VideoSha256=new string('a',64),
            Title="普通稿",Description="核对信息",Status="failed",AutoImported=true,Error="平台失败"};
        await using (var db=f.CreateDbContext()) { db.Tasks.Add(task);await db.SaveChangesAsync(); }
        await q.ReplanAutoAsync(Day);Assert.Equal("failed",(await q.ListAsync()).Single(t=>t.Id==task.Id).Status);
        await q.RetryAndConfirmAsync(task.Id,Day);
        var current=(await q.ListAsync()).Single(t=>t.Id==task.Id);
        Assert.Equal("confirmed",current.Status);Assert.Equal(a.Id,current.AccountId);Assert.False(current.AutoImported);
        await Assert.ThrowsAsync<InvalidOperationException>(()=>q.RetryAndConfirmAsync(task.Id,Day));
    }

}


