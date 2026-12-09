using MixCut.Services.Publishing;
using Xunit;
namespace MixCut.Tests.Services;

public class PublishSchedulerTests
{
    [Fact]
    public void DouyinGapDefaultsToHourAndKeepsStrongerRules()
    {
        var account = Valid(); account.GapMinutesOverride = 5;
        var previous = On(account, Day.AddHours(9));
        var task = new PublishTask { Platform = "douyin", IsTest = true };
        Assert.NotNull(PublishScheduler.Conflict(task, account, Day.AddHours(9).AddMinutes(59), [previous], ScheduleOptions.Parse("", 0)));
        Assert.Null(PublishScheduler.Conflict(task, account, Day.AddHours(10), [previous], ScheduleOptions.Parse("", 0)));
        Assert.NotNull(PublishScheduler.Conflict(task, account, Day.AddHours(10), [previous], ScheduleOptions.Parse("", 120)));
        Assert.Null(PublishScheduler.Conflict(task, account, Day.AddHours(9).AddMinutes(30), [previous], ScheduleOptions.Parse("", 0, null, 20)));
        var plan = PublishScheduler.Plan([task], [account], [previous], Day, Day, Day.AddHours(9), ScheduleOptions.Parse("", 0));
        Assert.Equal(Day.AddHours(10), Assert.Single(plan).Time);
    }
    private static readonly DateTime Day = new(2027, 1, 4);
    private static readonly ScheduleOptions Options = ScheduleOptions.Parse("09:00-11:30,12:00-13:30,17:30-21:30", 180);
    private static PublishAccount Valid(string platform = "douyin") => new() { Platform = platform, Name = "测试号", LoginStatus = "ok" };
    private static PublishTask On(PublishAccount a, DateTime time, string batch = "") =>
        new() { Platform = a.Platform, AccountId = a.Id, ScheduledAt = time, BatchKey = batch };

    [Fact]
    public void RespectsQuotaGapWindowsAndUnavailableAccounts()
    {
        var a = Valid(); var paused = Valid(); paused.Paused = true;
        var expired = Valid(); expired.LoginStatus = "expired";
        var tasks = Enumerable.Range(0, 4).Select(_ => new PublishTask { Platform = "douyin" }).ToList();
        var plan = PublishScheduler.Plan(tasks, [a, paused, expired, Valid("channels")],
            [On(a, Day.AddHours(9))], Day, Day, Day.AddHours(9), Options with { DailyLimit = 2 });
        var only = Assert.Single(plan, p => p.Time.HasValue);
        Assert.Equal(Day.AddHours(12), only.Time); Assert.Equal(a.Id, only.AccountId);
        Assert.Equal(3, plan.Count(p => p.AccountId == null));
        Assert.NotNull(PublishScheduler.Conflict(tasks[0], a, Day.AddHours(14), [], Options));
    }

    [Fact]
    public void SameBatchHasNoSpecialDailyOrSevenDayRestriction()
    {
        var a = Valid(); a.Stage = "mature";
        var t = new PublishTask { Platform = "douyin", BatchKey = "模板一" };
        Assert.Null(PublishScheduler.Conflict(t, a, Day.AddHours(18), [On(a, Day.AddHours(9), t.BatchKey)], Options));
        var future = new[] { On(a, Day.AddDays(1).AddHours(9), t.BatchKey), On(a, Day.AddDays(6).AddHours(9), t.BatchKey) };
        Assert.Null(PublishScheduler.Conflict(t, a, Day.AddHours(9), future, Options));
        Assert.Null(PublishScheduler.Conflict(t, a, Day.AddDays(8).AddHours(9), future, Options));
    }

    [Fact]
    public void PrefersFreshChannelsLoginAndWarnsWhenOnlyOldLoginIsAvailable()
    {
        var old = Valid("channels"); old.LastLoginAt = Day.AddDays(-1);
        var fresh = Valid("channels"); fresh.LastLoginAt = Day;
        var t = new PublishTask { Platform = "channels" };
        Assert.Equal(fresh.Id, PublishScheduler.Plan([t], [old, fresh], [], Day, Day, Day, Options)[0].AccountId);
        Assert.True(PublishScheduler.Plan([t], [old], [], Day, Day, Day, Options)[0].NeedsLogin);
        Assert.False(PublishScheduler.NeedsScan(fresh, Day.AddHours(20)));
    }

    [Fact]
    public void OverridesQuotaAndKeepsRealPublicationTimeForMinimumGap()
    {
        var a = Valid(); a.DailyLimitOverride = 1;
        var actual = On(a, Day.AddDays(-1).AddHours(9));
        actual.Status = "published"; actual.PublishedAt = Day.AddHours(10);
        Assert.Null(PublishScheduler.Plan([new() { Platform = a.Platform }], [a], [actual], Day, Day, Day, Options)[0].Time);
    }
    [Fact]
    public void TestTasksBypassDailyQuotaButRemainSpacedAndDoNotConsumeNormalQuota()
    {
        var a = Valid(); a.DailyLimitOverride = 1;
        var previous = On(a, Day.AddHours(9)); previous.IsTest = true;
        var test = new PublishTask { Platform = a.Platform, IsTest = true };
        Assert.Null(PublishScheduler.Conflict(test, a, Day.AddHours(12), [previous], Options));
        Assert.NotNull(PublishScheduler.Conflict(test, a, Day.AddHours(10), [previous], Options));
        Assert.Null(PublishScheduler.Conflict(new PublishTask { Platform = a.Platform }, a, Day.AddHours(12), [previous], Options));
        Assert.Null(PublishScheduler.Conflict(test, a, Day.AddHours(10), [previous], Options, ignoreDrafts: true));
        previous.Status = "confirmed";
        Assert.NotNull(PublishScheduler.Conflict(test, a, Day.AddHours(10), [previous], Options, ignoreDrafts: true));
    }
    [Fact]
    public void DefaultsAllowConsecutiveTasksAndFiltersContentTypes()
    {
        var a=Valid(); a.ContentTypes="factory";
        var b=Valid(); b.Name="科普"; b.ContentTypes="article";
        var opts=ScheduleOptions.Parse("",0);
        var drafts=new [] { new PublishTask { Platform="douyin", ContentType="factory", VideoSha256="a" },
                            new PublishTask { Platform="douyin", ContentType="article", VideoSha256="b" } };
        var result=PublishScheduler.Plan(drafts,[a,b],[],Day,Day,Day,opts);
        Assert.Equal(a.Id,result.Single(p=>p.TaskId==drafts[0].Id).AccountId);
        Assert.Equal(b.Id,result.Single(p=>p.TaskId==drafts[1].Id).AccountId);
        Assert.All(result,p=>Assert.Equal(Day,p.Time));
    }
    [Fact]
    public void AccountOverridesGlobalLimitAndGapAndSameVideoUsesDistinctAccounts()
    {
        var a=Valid();a.DailyLimitOverride=0;a.GapMinutesOverride=0;
        var b=Valid();b.Name="第二号";b.DailyLimitOverride=0;
        var opts=ScheduleOptions.Parse("",60,1);
        var previous=On(a,Day.AddHours(9));
        Assert.NotNull(PublishScheduler.Conflict(new PublishTask{Platform="douyin"},a,Day.AddHours(9),[previous],opts));
        var drafts=new [] {new PublishTask { Platform="douyin",VideoSha256="same" }, new PublishTask { Platform="douyin",VideoSha256="same" }};
        var plan=PublishScheduler.Plan(drafts,[a,b],[],Day,Day,Day,opts);
        Assert.Equal(2,plan.Select(x=>x.AccountId).Distinct().Count());
    }
    [Fact]
    public void CanPlanBeyondSevenDaysAndBalancesTwoToOne()
    {
        var a=Valid();a.FactoryRatio=2;a.ArticleRatio=1;a.DailyLimitOverride=1;
        var occupied=Enumerable.Range(0,9).Select(i=>On(a,Day.AddDays(i))).ToArray();
        var opts=ScheduleOptions.Parse("",0);
        var task=new PublishTask{Platform="douyin",ContentType="factory"};
        var result=PublishScheduler.Plan([task],[a],occupied,Day,Day.AddDays(30),Day,opts);
        Assert.Equal(Day.AddDays(9),result[0].Time);
        a.DailyLimitOverride=null;
        var mixed=Enumerable.Range(0,6).Select(i=>new PublishTask{Platform="douyin",ContentType=i<4?"factory":"article"}).ToArray();
        var ordered=PublishScheduler.Plan(mixed,[a],[],Day,Day,Day,opts);
        Assert.Equal(new[]{"factory","article","factory","factory","article","factory"},ordered.Select(x=>mixed.Single(t=>t.Id==x.TaskId).ContentType));
    }
    [Fact]
    public void TenTasksBalanceAndWaitForAvailableAccounts()
    {
        var a=Valid(); a.Name="A"; var b=Valid(); b.Name="B";
        var tasks=Enumerable.Range(0,10).Select(i=>new PublishTask { Platform="douyin",VideoSha256=i.ToString(),ContentType="factory" }).ToList();
        var options=ScheduleOptions.Parse("",0);
        var both=PublishScheduler.Plan(tasks,[a,b],[],Day,Day,Day,options);
        Assert.Equal(5,both.Count(x=>x.AccountId==a.Id)); Assert.Equal(5,both.Count(x=>x.AccountId==b.Id));
        a.LoginStatus="expired";var one=PublishScheduler.Plan(tasks,[a,b],[],Day,Day,Day,options);Assert.All(one,x=>Assert.Equal(b.Id,x.AccountId));
        b.Paused=true;var none=PublishScheduler.Plan(tasks,[a,b],[],Day,Day,Day,options);Assert.All(none,x=>Assert.Null(x.AccountId));
        a.LoginStatus="ok";b.Paused=false;var restored=PublishScheduler.Plan(tasks,[a,b],[],Day,Day,Day,options);Assert.Equal(5,restored.Count(x=>x.AccountId==a.Id));Assert.Equal(5,restored.Count(x=>x.AccountId==b.Id));
    }
}
