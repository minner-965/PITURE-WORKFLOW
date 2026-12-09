using System.Globalization;
namespace MixCut.Services.Publishing;

public sealed record PublishWindow(TimeSpan Start, TimeSpan End);
public sealed record ScheduleOptions(IReadOnlyList<PublishWindow> Windows, TimeSpan Gap, int? DailyLimit = null, int DouyinGapMinutes = 60)
{
    public static ScheduleOptions Parse(string input, int gapMinutes, int? dailyLimit = null, int douyinGapMinutes = 60)
    {
        if (gapMinutes < 0 || douyinGapMinutes < 0 || dailyLimit <= 0) throw new ArgumentException("间隔不能为负，每日上限须为正整数或留空。");
        var windows = new List<PublishWindow>();
        if (string.IsNullOrWhiteSpace(input)) return new([new(TimeSpan.Zero, TimeSpan.FromDays(1) - TimeSpan.FromTicks(1))], TimeSpan.FromMinutes(gapMinutes), dailyLimit, douyinGapMinutes);
        foreach (string part in input.Replace('，', ',').Replace('–', '-').Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
        {
            var pieces = part.Split('-', StringSplitOptions.TrimEntries);
            if (pieces.Length != 2 || !TimeOnly.TryParseExact(pieces[0], "HH:mm", CultureInfo.InvariantCulture, DateTimeStyles.None, out var start) ||
                !TimeOnly.TryParseExact(pieces[1], "HH:mm", CultureInfo.InvariantCulture, DateTimeStyles.None, out var end) || start > end)
                throw new ArgumentException("时段格式示例：09:00-11:30,17:30-21:30。");
            windows.Add(new(start.ToTimeSpan(), end.ToTimeSpan()));
        }
        if (windows.Count == 0) throw new ArgumentException("请填写至少一个发布时间段。");
        return new(windows.OrderBy(w => w.Start).ToList(), TimeSpan.FromMinutes(gapMinutes), dailyLimit, douyinGapMinutes);
    }
}

public sealed record Placement(Guid TaskId, Guid? AccountId, DateTime? Time, bool NeedsLogin, string Reason);

public static class PublishScheduler
{
    public static bool NeedsScan(PublishAccount account, DateTime at) => account.Platform == "channels" &&
        (account.LastLoginAt == null || at > account.LastLoginAt.Value.AddHours(20));

    private static ScheduleOptions ForAccount(ScheduleOptions global, PublishAccount account)
    {
        var options = account.WindowsOverride == null ? global : ScheduleOptions.Parse(account.WindowsOverride, 0);
        int gap = account.GapMinutesOverride ?? (int)global.Gap.TotalMinutes;
        if (account.Platform == "douyin") gap = Math.Max(global.DouyinGapMinutes, Math.Max(gap, (int)global.Gap.TotalMinutes));
        return options with { Gap = TimeSpan.FromMinutes(gap), DouyinGapMinutes = global.DouyinGapMinutes,
            DailyLimit = account.DailyLimitOverride == 0 ? null : account.DailyLimitOverride ?? global.DailyLimit };
    }

    public static string? Conflict(PublishTask task, PublishAccount account, DateTime at,
        IEnumerable<PublishTask> occupied, ScheduleOptions options, bool checkWindow = true, bool requireKnownLogin = true, bool ignoreDrafts = false)
    {
        options = ForAccount(options, account);
        if (account.Paused || account.Platform != task.Platform || !PublishContentTypes.Accepts(account.ContentTypes, task.ContentType) || requireKnownLogin && account.LoginStatus != "ok")
            return "账号暂停、未登录或平台不匹配。";
        if (checkWindow && !options.Windows.Any(w => at.TimeOfDay >= w.Start && at.TimeOfDay <= w.End))
            return "时间位于发布时段以外。";
        var entries = occupied.Where(t => t.Id != task.Id && t.AccountId == account.Id && t.OccupiedAt.HasValue && (!ignoreDrafts || t.Status != "draft")).ToList();
        if (!task.IsTest && options.DailyLimit is int limit && entries.Count(t => !t.IsTest && t.OccupiedAt!.Value.Date == at.Date) >= limit) return "超过账号每日上限。";
        if (entries.Any(t => (t.OccupiedAt!.Value - at).Duration() < options.Gap)) return "同一账号两次发布的间隔不足。";
        return null;
    }

    public static List<Placement> Plan(IReadOnlyList<PublishTask> drafts, IReadOnlyList<PublishAccount> accounts,
        IEnumerable<PublishTask> reservations, DateTime first, DateTime last, DateTime now, ScheduleOptions options)
    {
        if (last.Date < first.Date) throw new ArgumentException("结束日期早于开始日期。");
        var selected = drafts.Select(t => t.Id).ToHashSet();
        var history = reservations.Where(t => !selected.Contains(t.Id)).ToList();
        var booked = history.Where(t => t.OccupiedAt.HasValue).ToList();
        var results = new List<Placement>();
        var pending = drafts.ToList();
        while (pending.Count > 0)
        {
            var platform = pending[0].Platform;
            var same = pending.Where(t => t.Platform == platform).ToList();
            var pool = accounts.Where(a => a.Platform == platform && !a.Paused && a.LoginStatus == "ok").ToList();
            int fWeight = Math.Max(1, pool.Sum(a => a.FactoryRatio)), aWeight = Math.Max(1, pool.Sum(a => a.ArticleRatio));
            int fCount = booked.Count(t => t.Platform == platform && t.ContentType == "factory" && t.OccupiedAt >= now.AddDays(-7));
            int aCount = booked.Count(t => t.Platform == platform && t.ContentType == "article" && t.OccupiedAt >= now.AddDays(-7));
            string desired = fCount * aWeight <= aCount * fWeight ? "factory" : "article";
            var draft = same.FirstOrDefault(t => t.ContentType == desired) ?? same[0];
            pending.Remove(draft);
            var eligible = accounts.Where(a => !a.Paused && a.LoginStatus == "ok" && a.Platform == draft.Platform && PublishContentTypes.Accepts(a.ContentTypes, draft.ContentType) && (draft.AccountId == null || a.Id == draft.AccountId) &&
                !history.Concat(booked).Any(t => t.AccountId == a.Id && t.Platform == draft.Platform && t.VideoSha256.Length > 0 && t.VideoSha256.Equals(draft.VideoSha256, StringComparison.OrdinalIgnoreCase) && t.Status != "withdrawn"))
                .OrderBy(a => NeedsScan(a, now))
                .ThenBy(a => booked.Count(t => t.AccountId == a.Id && t.OccupiedAt >= now.AddDays(-7)))
                .ThenBy(a => RatioPenalty(a, draft.ContentType, booked)).ThenBy(a => a.Name).ToList();
            Placement? picked = null;
            foreach (var account in eligible)
            {
                var others = booked.Where(t => t.AccountId == account.Id).ToList();
                DateTime? next = Earliest(draft, account, others, first, last, now, options);
                if (next == null) continue;
                var candidate = new Placement(draft.Id, account.Id, next, NeedsScan(account, next.Value), "");
                picked = candidate;
                break; // eligible order prioritizes recently less-used accounts and type ratio.
            }
            picked ??= new(draft.Id, null, null, false, eligible.Count == 0 ? "没有已登录且可用的同平台账号" : "日期范围内的发布上限或间隔无法满足");
            results.Add(picked);
            if (picked.Time.HasValue) booked.Add(new PublishTask
            {
                Id = draft.Id,
                AccountId = picked.AccountId,
                Platform = draft.Platform,
                BatchKey = draft.BatchKey,
                ContentType = draft.ContentType, VideoSha256 = draft.VideoSha256, Status = "draft",
                IsTest = draft.IsTest,
                ScheduledAt = picked.Time
            });
        }
        return results;
    }

    private static int RatioPenalty(PublishAccount a, string type, IEnumerable<PublishTask> booked)
    {
        var rows = booked.Where(t => t.AccountId == a.Id).ToList();
        int f = rows.Count(t => t.ContentType == "factory") + (type == "factory" ? 1 : 0);
        int c = rows.Count(t => t.ContentType == "article") + (type == "article" ? 1 : 0);
        return Math.Abs(f * a.ArticleRatio - c * a.FactoryRatio);
    }

    private static DateTime? Earliest(PublishTask task, PublishAccount account, List<PublishTask> others,
        DateTime first, DateTime last, DateTime now, ScheduleOptions options)
    {
        options = ForAccount(options, account);
        DateTime floor = now.Date.AddMinutes(Math.Ceiling(now.TimeOfDay.TotalMinutes));
        for (var day = first.Date < now.Date ? now.Date : first.Date; day <= last.Date; day = day.AddDays(1))
        {
            if (!task.IsTest && options.DailyLimit is int limit && others.Count(t => !t.IsTest && t.OccupiedAt!.Value.Date == day) >= limit) continue;
            foreach (var window in options.Windows)
            {
                var time = day + window.Start;
                if (time < floor) time = floor;
                while (time <= day + window.End)
                {
                    var near = others.Where(t => (t.OccupiedAt!.Value - time).Duration() < options.Gap)
                        .Select(t => t.OccupiedAt!.Value).OrderDescending().ToList();
                    if (near.Count == 0)
                    {
                        if (Conflict(task, account, time, others, options) == null) return time;
                        break; // Remaining batch and daily constraints apply to the entire date.
                    }
                    time = near[0] + options.Gap;
                    time = time.Date.AddMinutes(Math.Ceiling(time.TimeOfDay.TotalMinutes));
                }
            }
        }
        return null;
    }
}
