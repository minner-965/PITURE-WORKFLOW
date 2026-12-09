using System.Collections.Concurrent;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.VisualBasic.FileIO;

namespace MixCut.Services.Publishing;

public sealed class AccountService(IDbContextFactory<PublishingDb> factory, SidecarService sidecar, IPublishTransport? transport = null)
{
    private readonly ConcurrentDictionary<Guid, SemaphoreSlim> _gates = new();
    public event Action<string>? Notice;
    internal static bool VerificationPending(PublishingReply reply) => reply.Data.ValueKind == JsonValueKind.Object &&
        reply.Data.TryGetProperty("verification_pending", out var pending) && pending.ValueKind == JsonValueKind.True;

    public async Task<List<PublishAccount>> ListAsync(CancellationToken token = default)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var rows = await db.Accounts.AsNoTracking().OrderBy(a => a.Platform).ThenBy(a => a.Name).ToListAsync(token);
        var today = DateTime.Today;
        var tomorrow = today.AddDays(1);
        var counts = await db.Tasks.Where(t => t.AccountId != null && !t.IsTest && t.Status == "published" && t.PublishedAt >= today && t.PublishedAt < tomorrow)
            .GroupBy(t => t.AccountId!.Value).Select(g => new { Id = g.Key, Count = g.Count() }).ToDictionaryAsync(g => g.Id, g => g.Count, token);
        var preferences = await db.Preferences.AsNoTracking().SingleAsync(token);
        foreach (var row in rows)
        {
            row.PublishedToday = counts.GetValueOrDefault(row.Id);
            row.EffectiveDailyLimit = row.DailyLimitOverride == 0 ? null : row.DailyLimitOverride ?? preferences.DailyLimit;
        }
        return rows;
    }

    public async Task SaveAsync(PublishAccount input, bool requireExisting = false)
    {
        Normalize(input);
        await using var db = await factory.CreateDbContextAsync();
        var stored = await db.Accounts.FindAsync(input.Id);
        if (stored == null && requireExisting) throw new InvalidOperationException("该账号已删除，请刷新列表。");
        if (stored == null) { db.Accounts.Add(input); }
        else
        {
            if (stored.Platform != input.Platform) throw new ArgumentException("已有账号的平台固定，请为其他平台新增账号。");
            if (stored.Paused && !input.Paused) stored.ConsecutiveFailures = 0;
            stored.Name = input.Name; stored.Group = input.Group; stored.Stage = input.Stage;
            stored.Paused = input.Paused; stored.Note = input.Note; stored.DailyLimitOverride = input.DailyLimitOverride;
            stored.GapMinutesOverride = input.GapMinutesOverride; stored.WindowsOverride = input.WindowsOverride;
            stored.ContentTypes = input.ContentTypes; stored.FactoryRatio = input.FactoryRatio; stored.ArticleRatio = input.ArticleRatio;
        }
        await db.SaveChangesAsync();
        await new PublishQueue(factory).ReplanAutoAsync(DateTime.Now);
    }

    public async Task SetContentTypesAsync(IEnumerable<Guid> ids, string types)
    {
        var keys=ids.Distinct().ToArray();
        var parts=types.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Distinct().ToArray();
        if (keys.Length == 0 || parts.Length == 0 || parts.Any(x => !PublishContentTypes.Names.ContainsKey(x)))
            throw new ArgumentException("请选择账号和有效内容类型。");
        await using var db=await factory.CreateDbContextAsync();
        await using var tx=await db.Database.BeginTransactionAsync();
        var rows=await db.Accounts.Where(a=>keys.Contains(a.Id)).ToListAsync();
        if (rows.Count != keys.Length) throw new InvalidOperationException("账号列表已变化，请刷新。");
        foreach (var row in rows) row.ContentTypes=string.Join(',',parts);
        await db.SaveChangesAsync(); await tx.CommitAsync();
        await new PublishQueue(factory).ReplanAutoAsync(DateTime.Now);
    }

    private static void Normalize(PublishAccount account)
    {
        account.Platform = PublishPlatforms.Parse(account.Platform);
        account.Stage = PublishPlatforms.ParseStage(account.Stage);
        account.Name = account.Name.Trim();
        account.Group = account.Group.Trim();
        if (account.Name.Length == 0) throw new ArgumentException("请填写账号名。");
        if (account.DailyLimitOverride < 0 || account.GapMinutesOverride < 0) throw new ArgumentException("每日上限和间隔不能为负。");
        if (account.FactoryRatio < 1 || account.ArticleRatio < 1) throw new ArgumentException("内容比例须为正整数。");
        var types=account.ContentTypes.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries).Distinct().ToArray();
        if (types.Length == 0 || types.Any(x => !PublishContentTypes.Names.ContainsKey(x))) throw new ArgumentException("请选择有效的发布内容类型。");
        account.ContentTypes=string.Join(',', types);
        if (account.WindowsOverride != null) ScheduleOptions.Parse(account.WindowsOverride, account.GapMinutesOverride ?? 0);
    }

    /// <summary>只清理尚未绑定平台身份的临时扫码账号。</summary>
    public async Task DeletePendingScanAsync(Guid id)
    {
        var gate = _gates.GetOrAdd(id, _ => new(1, 1));
        await gate.WaitAsync();
        try
        {
            await using var db = await factory.CreateDbContextAsync();
            var row = await db.Accounts.SingleOrDefaultAsync(a => a.Id == id);
            if (row is null || row.PlatformUserId is not null || !row.Name.StartsWith("待扫码-", StringComparison.Ordinal)) return;
            if (await db.Tasks.AnyAsync(t => t.AccountId == id)) return;
            db.Accounts.Remove(row);
            await db.SaveChangesAsync();
            sidecar.RemoveLocalSession(row.Platform, id);
        }
        finally { gate.Release(); }
    }

    public async Task DeleteAsync(Guid id)
    {
        var gate = _gates.GetOrAdd(id, _ => new(1, 1));
        if (!await gate.WaitAsync(0)) throw new InvalidOperationException("账号正在执行操作，请稍后再删除。");
        try
        {
            await using var db = await factory.CreateDbContextAsync();
            await using var transaction = await db.Database.BeginTransactionAsync();
            var row = await db.Accounts.FindAsync(id);
            if (row == null) return;
            if (await db.Tasks.AnyAsync(t => t.AccountId == id && (t.Status == "confirmed" || t.Status == "publishing")))
                throw new InvalidOperationException("账号有待发布或正在发布的任务，请先处理任务。");
            await db.Tasks.Where(t => t.AccountId == id && t.Status == "draft").ExecuteUpdateAsync(set => set
                .SetProperty(t => t.ScheduledAt, (DateTime?)null).SetProperty(t => t.NeedsLogin, false)
                .SetProperty(t => t.PlanNote, "原账号已删除，请重新排期。"));
            db.Accounts.Remove(row);
            await db.SaveChangesAsync();
            await transaction.CommitAsync();
            sidecar.RemoveLocalSession(row.Platform, row.Id);
        }
        finally { gate.Release(); }
    }

    public async Task<(int Added, int Skipped)> ImportAsync(string file)
    {
        using var csv = new TextFieldParser(file, Encoding.UTF8, detectEncoding: true)
        { TextFieldType = FieldType.Delimited, HasFieldsEnclosedInQuotes = true };
        csv.SetDelimiters(",");
        string[] header = csv.ReadFields() ?? [];
        int Column(string cn, string en) => Array.FindIndex(header, h =>
            h.Trim().Equals(cn, StringComparison.OrdinalIgnoreCase) || h.Trim().Equals(en, StringComparison.OrdinalIgnoreCase));
        int platform = Column("平台", "platform"), name = Column("账号名", "name"),
            stage = Column("阶段", "stage"), group = Column("分组", "group");
        if (new[] { platform, name, stage, group }.Min() < 0) throw new ArgumentException("CSV 表头需包含「平台,账号名,阶段,分组」。");
        await using var db = await factory.CreateDbContextAsync();
        await using var transaction = await db.Database.BeginTransactionAsync();
        var existing = await db.Accounts.Select(a => new { a.Platform, a.Name }).ToListAsync();
        var seen = new HashSet<string>(existing.Select(a => a.Platform + "\n" + a.Name), StringComparer.OrdinalIgnoreCase);
        int added = 0, skipped = 0;
        while (!csv.EndOfData)
        {
            long line = csv.LineNumber;
            var values = csv.ReadFields() ?? [];
            if (values.All(string.IsNullOrWhiteSpace)) continue;
            if (values.Length != header.Length) throw new ArgumentException($"CSV 第 {line} 行列数不匹配。");
            var row = new PublishAccount { Platform = values[platform], Name = values[name], Stage = values[stage], Group = values[group] };
            try { Normalize(row); }
            catch (ArgumentException ex) { throw new ArgumentException($"CSV 第 {line} 行：{ex.Message}", ex); }
            if (!seen.Add(row.Platform + "\n" + row.Name)) { skipped++; continue; }
            db.Accounts.Add(row); added++;
        }
        await db.SaveChangesAsync();
        await transaction.CommitAsync();
        return (added, skipped);
    }

    public async Task<PublishingReply> AuthenticateAsync(Guid id, bool login, CancellationToken token)
    {
        var gate = _gates.GetOrAdd(id, _ => new(1, 1));
        if (!await gate.WaitAsync(0, token)) return PublishingReply.Failed("账号正在执行其他操作。");
        try { return await AuthenticateCoreAsync(id, login, token); }
        finally { gate.Release(); }
    }

    internal async Task<PublishingReply> AuthenticateCoreAsync(Guid id, bool login, CancellationToken token, string? screenshot = null,
        bool directConnection = false)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var account = await db.Accounts.FindAsync([id], token);
        if (account == null) return PublishingReply.Failed("账号已删除。");
        var command = new List<string> { login ? "login" : "check", "--platform", account.Platform, "--account", id.ToString("N") };
        bool identifiedPlatform = account.Platform is "douyin" or "xiaohongshu";
        if (identifiedPlatform && !login && !string.IsNullOrEmpty(account.PlatformUserId)) command.AddRange(["--expected-user-id", account.PlatformUserId]);
        if (!login && screenshot != null) command.AddRange(["--screenshot", screenshot]);
        if (!login && account.Platform == "douyin" && directConnection) command.Add("--direct");
        IProgress<string>? progress = account.Platform == "douyin" ? new Progress<string>(line =>
        {
            if (line.Contains("\"captcha_required\"")) Notice?.Invoke($"抖音账号「{account.Name}」等待人工验证。");
            else if (line.Contains("\"captcha_resolved\"")) Notice?.Invoke($"抖音账号「{account.Name}」验证已完成。");
            else if (line.Contains("\"captcha_pending\"")) Notice?.Invoke($"抖音账号「{account.Name}」验证尚未完成，请处理后再检查。");
        }) : null;
        var reply = await (transport ?? sidecar).ExecuteAsync(command, login ? TimeSpan.FromMinutes(10) : TimeSpan.FromSeconds(90), progress, token);
        if (VerificationPending(reply)) return reply;
        if (identifiedPlatform && login)
        {
            if (reply.LoggedIn != true) return reply;
            return await CompleteIdentityLoginAsync(db, account, reply, token);
        }
        if (identifiedPlatform && reply.LoggedIn != true)
        {
            account.LoginStatus = "expired"; account.LastCheckedAt = DateTime.Now;
            await db.SaveChangesAsync(token);
            return reply;
        }
        if (reply.LoggedIn == true && identifiedPlatform)
        {
            string? platformId = reply.Text("platform_user_id"), displayName = reply.Text("display_name");
            async Task<PublishingReply> InvalidIdentity(string reason)
            {
                account.LoginStatus = "expired"; account.LastCheckedAt = DateTime.Now;
                await db.SaveChangesAsync(token); return PublishingReply.Failed(reason);
            }
            if (string.IsNullOrWhiteSpace(platformId))
                return await InvalidIdentity("未取得平台稳定账号身份，不能发布。");
            if (account.PlatformUserId != null && account.PlatformUserId != platformId)
                return await InvalidIdentity("登录身份与已绑定账号不一致。");
            if (await db.Accounts.AnyAsync(a => a.Platform == account.Platform && a.PlatformUserId == platformId && a.Id != id, token))
            {
                if (account.Name.StartsWith("待扫码-", StringComparison.Ordinal))
                {
                    db.Accounts.Remove(account); await db.SaveChangesAsync(token); sidecar.RemoveLocalSession(account.Platform, id);
                }
                else return await InvalidIdentity("该平台账号已存在，请选择已有账号。");
                return PublishingReply.Failed("该平台账号已存在，请选择已有账号。");
            }
            account.PlatformUserId = platformId;
            UpdateProfile(account, reply);
        }
        if (reply.LoggedIn is bool valid)
        {
            var now = DateTime.Now;
            account.LastCheckedAt = now;
            account.LoginStatus = valid ? "ok" : account.LoginStatus == "never" ? "never" : "expired";
            if (login && valid) account.LastLoginAt = now;
            await db.SaveChangesAsync(token);
        }
        return reply;
    }


    private static void UpdateProfile(PublishAccount account, PublishingReply reply)
    {
        account.PlatformNickname = string.IsNullOrWhiteSpace(reply.Text("display_name")) ? null : reply.Text("display_name");
        account.PlatformHandle = string.IsNullOrWhiteSpace(reply.Text("handle")) ? null : reply.Text("handle");
        string? avatar = reply.Text("avatar_url");
        account.AvatarUrl = PublishAccount.IsPublicAvatar(avatar) ? avatar : null;
        if (account.Name.StartsWith("待扫码-", StringComparison.Ordinal))
            account.Name = account.PlatformNickname ?? "未识别-" + account.Id.ToString("N")[..8];
    }

    private async Task<PublishingReply> CompleteIdentityLoginAsync(PublishingDb db, PublishAccount original, PublishingReply scanned, CancellationToken token)
    {
        string? uid = scanned.Text("platform_user_id"), stage = scanned.Text("staged_session");
        if (string.IsNullOrWhiteSpace(uid) || string.IsNullOrWhiteSpace(stage)) return PublishingReply.Failed("扫码会话缺少平台身份，原账号未更改。");
        var channel = transport ?? sidecar;
        SemaphoreSlim? otherGate = null;
        try
        {
            await using var transaction = await db.Database.BeginTransactionAsync(token);
            var matched = await db.Accounts.SingleOrDefaultAsync(a => a.Platform == original.Platform && a.PlatformUserId == uid, token);
            PublishAccount target;
            if (matched != null) target = matched;
            else if (original.PlatformUserId == null && original.Name.StartsWith("待扫码-", StringComparison.Ordinal)) target = original;
            else
            {
                target = new PublishAccount { Platform = original.Platform, Name = "待扫码-" + Guid.NewGuid().ToString("N")[..8] };
                db.Accounts.Add(target);
            }
            if (target.Id != original.Id)
            {
                otherGate = _gates.GetOrAdd(target.Id, _ => new(1,1));
                if (!await otherGate.WaitAsync(0, token)) { otherGate = null; return PublishingReply.Failed("匹配账号正在执行操作，请稍后重试。"); }
                if (await db.Tasks.AnyAsync(t => t.AccountId == target.Id && t.Status == "publishing", token))
                    return PublishingReply.Failed("匹配账号正在发布，请稍后重试。");
            }
            target.PlatformUserId = uid;
            UpdateProfile(target, scanned);
            target.LoginStatus = "ok"; target.LastLoginAt = target.LastCheckedAt = DateTime.Now;
            await db.SaveChangesAsync(token); // reserve the unique platform identity before touching the session
            var committed = await channel.ExecuteAsync(["commit-login", "--platform", target.Platform, "--account", target.Id.ToString("N"), "--staged-session", stage, "--expected-user-id", uid], TimeSpan.FromSeconds(90), null, token);
            if (!committed.Ok || committed.LoggedIn != true || committed.Text("platform_user_id") != uid)
                return PublishingReply.Failed(committed.Error.Length > 0 ? committed.Error : "暂存会话身份未确认，原账号未更改。");
            if (target.Id != original.Id && original.Name.StartsWith("待扫码-", StringComparison.Ordinal) &&
                !await db.Tasks.AnyAsync(t => t.AccountId == original.Id, token)) db.Accounts.Remove(original);
            await db.SaveChangesAsync(token); await transaction.CommitAsync(token);
            var result = JsonSerializer.SerializeToElement(new { logged_in = true, platform_user_id = uid,
                display_name = target.PlatformNickname, redirected = target.Id != original.Id, account_id = target.Id, account_name = target.Name });
            return new PublishingReply(true, result, "");
        }
        finally
        {
            if (otherGate != null) otherGate.Release();
            try { await channel.ExecuteAsync(["discard-login", "--platform", original.Platform, "--account", original.Id.ToString("N"), "--staged-session", stage], TimeSpan.FromSeconds(15), null, CancellationToken.None); }
            catch (Exception) { /* no live account session is touched by cleanup */ }
        }
    }

    public async Task<List<string>> CheckBatchAsync(IEnumerable<PublishAccount> accounts, IProgress<string>? progress, CancellationToken token)
    {
        var rows = accounts.ToList();
        var issues = new List<string>();
        for (int index = 0; index < rows.Count; index++)
        {
            var a = rows[index];
            progress?.Report($"正在检查 {index + 1}/{rows.Count}　{a.PlatformLabel} · {a.Name}");
            var reply = await AuthenticateAsync(a.Id, false, token);
            if (reply.LoggedIn != true) issues.Add($"{a.PlatformLabel} · {a.Name}（{reply.Error}）");
        }
        return issues;
    }

    internal async Task<bool> TryUseAccountAsync(Guid id, Func<Task<bool>> action, CancellationToken token)
    {
        var gate = _gates.GetOrAdd(id, _ => new(1, 1));
        if (!await gate.WaitAsync(0, token)) return false;
        try { return await action(); }
        finally { gate.Release(); }
    }

    public async Task<string> FindPublishedLinkAsync(Guid taskId, CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var task = await db.Tasks.AsNoTracking().SingleAsync(t => t.Id == taskId, token);
        if (task.Status != "published" || task.AccountId is not Guid account)
            throw new InvalidOperationException("请先选择已发布的作品。");
        if (task.PostUrl.Length > 0) return task.PostUrl;
        string? found = null;
        bool available = await TryUseAccountAsync(account, async () =>
        {
            var owner = await db.Accounts.AsNoTracking().SingleAsync(a => a.Id == account, token);
            List<string> command = ["check", "--platform", task.Platform, "--account", account.ToString("N"),
                "--find-title", task.Title, "--find-description", task.Description];
            if (!string.IsNullOrWhiteSpace(owner.PlatformUserId)) command.AddRange(["--expected-user-id", owner.PlatformUserId]);
            if ((task.StartedAt ?? task.PublishedAt) is DateTime at)
                command.AddRange(["--posted-after", new DateTimeOffset(DateTime.SpecifyKind(at, DateTimeKind.Local)).ToUnixTimeSeconds().ToString()]);
            if (PublishRunner.ReadReportedWorkId(task.UploadEvidence) is string id) command.AddRange(["--expect-work-id", id]);
            var reply = await (transport ?? sidecar).ExecuteAsync(command, TimeSpan.FromMinutes(2), null, token);
            if (reply.LoggedIn != true || (!string.IsNullOrWhiteSpace(owner.PlatformUserId) && reply.Text("platform_user_id") != owner.PlatformUserId))
                throw new InvalidOperationException(reply.Error.Length > 0 ? reply.Error : "请先复检账号登录。");
            if (!reply.Data.TryGetProperty("receipt", out var receipt) ||
                !receipt.TryGetProperty("status", out var state) || state.GetString() != "found")
                throw new InvalidOperationException("平台作品管理尚未核对到唯一的作品。");
            string? link = receipt.TryGetProperty("post_url", out var url) ? url.GetString() : null;
            if (!Uri.TryCreate(link, UriKind.Absolute, out var uri) || !IsPlatformLink(task.Platform, uri))
                throw new InvalidOperationException("平台作品管理已核对作品，尚未取得可打开的作品链接。");
            found = uri.AbsoluteUri;
            await db.Tasks.Where(t => t.Id == taskId && t.Status == "published" && t.AccountId == account &&
                t.Title == task.Title && t.PostUrl == "").ExecuteUpdateAsync(p => p.SetProperty(t => t.PostUrl, found), token);
            return true;
        }, token);
        if (!available) throw new InvalidOperationException("账号正在执行其他操作，请稍后核对作品。");
        return found!;
    }

    internal static bool IsPlatformLink(string platform, Uri uri) =>
        uri.Scheme == Uri.UriSchemeHttps && uri.IsDefaultPort && uri.UserInfo.Length == 0 && (platform switch
        {
            "douyin" => uri.Host is "www.douyin.com" or "v.douyin.com" or "www.iesdouyin.com"
                || (uri.Host == "creator.douyin.com" && System.Text.RegularExpressions.Regex.IsMatch(uri.AbsolutePath,
                    @"^/creator-micro/work-management/work-detail/[0-9]{15,22}/?$")),
            "xiaohongshu" => uri.Host is "www.xiaohongshu.com" or "xhslink.com" or "xhslink.cn",
            "channels" => uri.Host == "weixin.qq.com" && uri.AbsolutePath.StartsWith("/sph/", StringComparison.Ordinal),
            _ => false
        });

    public async Task<PublishPreferences> GetPreferencesAsync()
    {
        await using var db = await factory.CreateDbContextAsync();
        return await db.Preferences.AsNoTracking().SingleAsync();
    }

    public async Task SetCheckTimeAsync(string input)
    {
        if (!TimeOnly.TryParseExact(input.Trim(), "HH:mm", CultureInfo.InvariantCulture, DateTimeStyles.None, out var time))
            throw new ArgumentException("请使用 24 小时制填写检查时间，例如 08:30。");
        await using var db = await factory.CreateDbContextAsync();
        await db.Preferences.ExecuteUpdateAsync(s => s.SetProperty(p => p.CheckTime, time.ToString("HH:mm", CultureInfo.InvariantCulture)));
    }

    public async Task SetCadenceAsync(int douyinGapMinutes, int loginCheckHours)
    {
        if (douyinGapMinutes < 0 || douyinGapMinutes > 10080 || loginCheckHours < 1 || loginCheckHours > 720)
            throw new ArgumentException("抖音间隔请填写 0–10080 分钟，后台登录检查间隔请填写 1–720 小时。");
        await using var db = await factory.CreateDbContextAsync();
        await db.Preferences.ExecuteUpdateAsync(s => s.SetProperty(p => p.DouyinGapMinutes, douyinGapMinutes)
            .SetProperty(p => p.LoginCheckHours, loginCheckHours));
        await new PublishQueue(factory).ReplanAutoAsync(DateTime.Now);
    }

    public async Task<List<string>?> DailyCheckAsync(DateTime now, CancellationToken token)
    {
        var prefs = await GetPreferencesAsync();
        if (TimeOnly.FromDateTime(now) < TimeOnly.ParseExact(prefs.CheckTime, "HH:mm", CultureInfo.InvariantCulture)) return null;
        var rows = await ListAsync(token);
        var due = rows.Where(a => new[] { a.LastBackgroundCheckAt, a.LastCheckedAt }.Where(t => t.HasValue)
            .DefaultIfEmpty(null).Max() is not DateTime last || now >= last.AddHours(prefs.LoginCheckHours)).ToList();
        if (due.Count == 0) return null;
        var issues = new List<string>();
        foreach (var account in due)
        {
            await TryUseAccountAsync(account.Id, async () =>
            {
                await using var db = await factory.CreateDbContextAsync(token);
                await db.Accounts.Where(a => a.Id == account.Id).ExecuteUpdateAsync(s => s.SetProperty(a => a.LastBackgroundCheckAt, now), token);
                var reply = await AuthenticateCoreAsync(account.Id, false, token);
                if (reply.LoggedIn != true) issues.Add($"{account.PlatformLabel} · {account.Name}（{reply.Error}）");
                return true;
            }, token);
        }
        return issues;
    }
}
