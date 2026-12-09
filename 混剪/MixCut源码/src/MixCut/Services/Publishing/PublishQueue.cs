using System.IO;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Content;
namespace MixCut.Services.Publishing;

public sealed partial class PublishQueue(IDbContextFactory<PublishingDb> factory)
{
    public async Task<List<PublishTask>> ListAsync()
    {
        await using var db = await factory.CreateDbContextAsync();
        var names = await db.Accounts.ToDictionaryAsync(a => a.Id, a => a.Name);
        var rows = await db.Tasks.AsNoTracking().OrderByDescending(t => t.CreatedAt).ThenBy(t => t.VideoPath).ThenBy(t => t.Platform).ToListAsync();
        foreach (var row in rows) if (row.AccountId is { } id) row.AccountName = names.GetValueOrDefault(id, "");
        return rows;
    }

    public Task<(int Added, int Skipped)> ImportAsync(IReadOnlyList<PublishMedia> media, IEnumerable<string> targetPlatforms,
        string titleTemplate, string descriptionTemplate, string tags, CancellationToken token = default, bool isTest = false) =>
        ImportCoreAsync(media, targetPlatforms, titleTemplate, descriptionTemplate, tags, false, token, isTest);

    internal Task<(int Added, int Skipped)> ImportOutboxFileAsync(PublishMedia media, IEnumerable<string> targets, CancellationToken token) =>
        ImportCoreAsync([media], targets, "{标题}", "", "", true, token);

    public Task<(int Added, int Skipped)> ImportInboxFileAsync(PublishMedia media, string platform, Guid accountId, bool isTest, CancellationToken token = default) =>
        ImportCoreAsync([media], [platform], "{标题}", "", "", true, token, isTest, accountId);

    private async Task<(int Added, int Skipped)> ImportCoreAsync(IReadOnlyList<PublishMedia> media, IEnumerable<string> targetPlatforms,
        string titleTemplate, string descriptionTemplate, string tags, bool fromOutbox, CancellationToken token, bool isTest = false, Guid? scopedAccount = null)
    {
        var targets = targetPlatforms.Select(PublishPlatforms.Parse).Distinct().ToList();
        if (targets.Count == 0 || media.Count == 0) throw new ArgumentException("请选择至少一个平台和一条 MP4 成片。");
        await Task.Run(() => ReferenceMedia.CheckFiles(media.Select(m => m.File)), token);
        var planned = new List<PublishTask>();
        for (int i = 0; i < media.Count; i++)
        {
            var m = media[i];
            string file = Path.GetFullPath(m.File);
            if (!File.Exists(file) || !Path.GetExtension(file).Equals(".mp4", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException($"成片缺失或格式错误：{file}");
            string hash = await PublishSources.HashAsync(file, token);
            if (m.ExpectedSha.Length > 0 && !string.Equals(hash, m.ExpectedSha, StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException($"成片与交付记录不一致：{Path.GetFileName(file)}");
            string name = Path.GetFileNameWithoutExtension(file);
            foreach (string platform in targets)
            {
                string Fill(string value) => value.Replace("{文件名}", name).Replace("{序号}", (i + 1).ToString())
                    .Replace("{标题}", m.Title.Length > 0 ? m.Title : name).Replace("{平台}", PublishPlatforms.Names[platform]).Trim();
                string title = Fill(titleTemplate);
                if (title.Length == 0) throw new ArgumentException("请填写标题或标题模板。");
                planned.Add(new PublishTask
                {
                    VideoPath = file,
                    VideoSha256 = hash,
                    Platform = platform,
                    Title = fromOutbox && m.PublishTextHash.Length > 0 ? InboxPublishingCopy.TitleForPlatform(title, platform, m.Description, m.Tags) : title,
                    Description = descriptionTemplate.Length == 0 ? m.Description : Fill(descriptionTemplate),
                    Tags = string.Join(",", new[] { m.Tags, tags }.Where(s => s.Length > 0)),
                    BatchKey = m.BatchKey,
                    ContentType = m.ContentType,
                    PublishTextHash = m.PublishTextHash,
                    SourceApprovalId = m.SourceApprovalId,
                    PlanNote = m.CopyIssue,
                    AutoImported = fromOutbox && scopedAccount == null,
                    InboxOrigin = scopedAccount != null ? "指定目录自动收件" : fromOutbox ? "默认目录自动收件" : "",
                    IsTest = isTest,
                    AccountId = scopedAccount
                });
            }
        }
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        if (fromOutbox)
        {
            var baseline = await PublishInbox.ReadBaselineAsync(db, token);
            planned.RemoveAll(t => PublishInbox.IsExcluded(baseline, t.VideoPath, t.VideoSha256));
            if (planned.Count == 0) return (0, targets.Count * media.Count);
        }
        if (fromOutbox && scopedAccount == null)
        {
            var retracted = await db.RetractedBatches.Select(b => b.BatchKey).ToListAsync(token);
            planned.RemoveAll(t => retracted.Contains(t.BatchKey));
            var preferences = await db.Preferences.AsNoTracking().SingleAsync(token);
            if (!preferences.AutoImportEnabled) return (0, planned.Count);
            var allowed = preferences.AutoImportPlatforms.Split(',');
            planned.RemoveAll(t => !allowed.Contains(t.Platform));
            if (planned.Count == 0) return (0, targets.Count * media.Count);
        }
        var hashes = planned.Select(t => t.VideoSha256).Distinct().ToArray();
        var existing = await db.Tasks.Where(t => hashes.Contains(t.VideoSha256.ToLower()) && (fromOutbox || t.Status != "withdrawn"))
            .Select(t => new { t.VideoPath, t.VideoSha256, t.Platform }).ToListAsync(token);
        var keys = existing.Select(t => (fromOutbox ? "" : t.VideoPath.ToUpperInvariant(), t.VideoSha256.ToLowerInvariant(), t.Platform)).ToHashSet();
        int added = 0;
        if (fromOutbox && scopedAccount == null)
            foreach (var changed in planned.Select(p => (p.VideoPath, p.VideoSha256)).Distinct())
                await db.Tasks.Where(t => t.AutoImported && t.VideoPath == changed.VideoPath && t.VideoSha256 != changed.VideoSha256
                        && (t.Status == "draft" || t.Status == "confirmed"))
                    .ExecuteUpdateAsync(q => q.SetProperty(t => t.Status, "withdrawn").SetProperty(t => t.ConfirmedAt, (DateTime?)null)
                        .SetProperty(t => t.PlanNote, "同一路径已有新的成片版本"), token);
        foreach (var row in planned)
            if (keys.Add((fromOutbox ? "" : row.VideoPath.ToUpperInvariant(), row.VideoSha256, row.Platform)))
            {
                db.Tasks.Add(row);
                added++;
            }
        await db.SaveChangesAsync(token); await tx.CommitAsync(token); return (added, targets.Count * media.Count - added);
    }

    public async Task<List<Placement>> PlanAsync(IEnumerable<Guid> requested, DateTime first, DateTime last, string windows, int minutes, DateTime now, bool savePreferences = true)
    {
        var ids = requested.ToHashSet();
        if (ids.Count == 0) throw new ArgumentException("请先选择待排期的草稿。");
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var all = await db.Tasks.OrderBy(t => t.CreatedAt).ThenBy(t => t.VideoPath).ToListAsync();
        var drafts = all.Where(t => ids.Contains(t.Id) && t.Status == "draft").ToList();
        if (drafts.Count != ids.Count) throw new InvalidOperationException("部分任务已经改变，请刷新后重新选择草稿。");
        var prefs = await db.Preferences.SingleAsync();
        var options = ScheduleOptions.Parse(windows, minutes, prefs.DailyLimit, prefs.DouyinGapMinutes);
        var result = await ApplyPlanAsync(db, drafts, all, first, last, now, options, default);
        foreach (var draft in drafts) draft.AutoImported = false;
        if (savePreferences) { prefs.Windows = windows; prefs.GapMinutes = minutes; }
        await db.SaveChangesAsync(); await tx.CommitAsync();
        if (savePreferences) await ReplanAutoAsync(now);
        return result;
    }

    internal async Task<bool> PlanOutboxDraftsAsync(DateTime now, CancellationToken token)
        => await PlanAutomaticAsync(now, token, false);

    public async Task ReplanAutoAsync(DateTime now, CancellationToken token = default)
        => await PlanAutomaticAsync(now, token, true);

    public async Task SavePolicyAsync(int? dailyLimit, int gapMinutes, string windows, int accountsPerPlatform,
        bool aiDouyin, bool aiXiaohongshu, bool aiChannels, DateTime now)
    {
        ScheduleOptions.Parse(windows, gapMinutes, dailyLimit);
        if (accountsPerPlatform < 1) throw new ArgumentException("每平台账号数须为正整数。");
        await using (var db = await factory.CreateDbContextAsync())
        {
            var p = await db.Preferences.SingleAsync();
            p.DailyLimit = dailyLimit; p.GapMinutes = gapMinutes; p.Windows = windows.Trim();
            p.AccountsPerPlatform = accountsPerPlatform;
            p.DeclareAiDouyin = aiDouyin; p.DeclareAiXiaohongshu = aiXiaohongshu; p.DeclareAiChannels = aiChannels;
            await db.SaveChangesAsync();
        }
        await ReplanAutoAsync(now);
    }

    private async Task<bool> PlanAutomaticAsync(DateTime now, CancellationToken token, bool replan)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        var prefs = await db.Preferences.SingleAsync(token);
        if (!prefs.AutoImportEnabled && !replan) return false;
        var all = await db.Tasks.OrderBy(t => t.CreatedAt).ThenBy(t => t.VideoPath).ToListAsync(token);
        var groups = all.Where(t => t.AutoImported && (t.Status is "draft" or "confirmed"))
            .GroupBy(t => (t.Platform, Hash: t.VideoSha256.ToLowerInvariant())).ToList();
        foreach (var group in groups)
        {
            var sample = group.First();
            int existing = all.Count(t => t.Platform == sample.Platform &&
                t.VideoSha256.Equals(sample.VideoSha256, StringComparison.OrdinalIgnoreCase) && t.Status != "withdrawn");
            for (int n = existing; n < prefs.AccountsPerPlatform; n++)
            {
                var clone = new PublishTask { VideoPath=sample.VideoPath, VideoSha256=sample.VideoSha256,
                    Platform=sample.Platform, ContentType=sample.ContentType, Title=sample.Title, Description=sample.Description,
                    Tags=sample.Tags, BatchKey=sample.BatchKey, AutoImported=true, InboxOrigin=sample.InboxOrigin,
                    PublishTextHash=sample.PublishTextHash, SourceApprovalId=sample.SourceApprovalId,
                    IsTest=sample.IsTest, RequirePublic=sample.RequirePublic, DirectConnection=sample.DirectConnection };
                db.Tasks.Add(clone); all.Add(clone);
            }
            if (replan && existing > prefs.AccountsPerPlatform)
            {
                int remove=existing-prefs.AccountsPerPlatform;
                foreach (var extra in group.Where(t => t.Status is "draft" or "confirmed").OrderByDescending(t => t.CreatedAt).Take(remove))
                { extra.Status="withdrawn"; extra.ConfirmedAt=null; extra.ScheduledAt=null; }
            }
        }
        var drafts=all.Where(t => t.AutoImported && (t.Status == "draft" || replan && t.Status == "confirmed")).ToList();
        if (drafts.Count == 0) { var updated=await db.SaveChangesAsync(token); await tx.CommitAsync(token); return updated>0; }
        foreach (var t in drafts) { t.AccountId=null; t.ScheduledAt=null; if (replan) { t.Status="draft"; t.ConfirmedAt=null; } }
        var placements=await ApplyPlanAsync(db, drafts, all, now.Date, DateTime.MaxValue.Date.AddDays(-1), now,
            ScheduleOptions.Parse(prefs.Windows, prefs.GapMinutes, prefs.DailyLimit, prefs.DouyinGapMinutes), token);
        if (prefs.AutoPublishEnabled)
        {
            var blocked=PublishCompliance.LoadBlocked();
            foreach (var task in drafts.Where(t => t.AccountId != null && t.ScheduledAt.HasValue))
            {
                try
                {
                    var existingSameVideo = all.Where(x => x.Id != task.Id && x.Platform == task.Platform && task.VideoSha256.Length > 0 &&
                        x.VideoSha256.Equals(task.VideoSha256, StringComparison.OrdinalIgnoreCase) &&
                        x.Status is "confirmed" or "publishing" or "submitted_pending" or "verification_pending" or "published" or "failed").ToList();
                    if (existingSameVideo.Count >= prefs.AccountsPerPlatform || existingSameVideo.Any(x => x.AccountId == task.AccountId))
                        throw new InvalidOperationException("该视频已达到同平台账号数限制或账号重复。 ");
                    if (task.PublishTextHash.Length != 64 || !task.PublishTextHash.All(Uri.IsHexDigit))
                        throw new InvalidOperationException("缺少已核验的发布文字指纹，待处理。");
                    if (task.ContentType == "factory" && (task.SourceApprovalId.Length != 32 || !task.SourceApprovalId.All(Uri.IsHexDigit)))
                        throw new InvalidOperationException("缺少有效的正文审批号，待处理。");
                    PublishCompliance.CheckField("标题",task.Title,blocked); PublishCompliance.CheckField("描述",task.Description,blocked);
                    PublishCompliance.CheckField("话题",task.Tags,blocked);
                    task.Status="confirmed";task.ConfirmedAt=now;
                }
                catch (InvalidOperationException e) { task.PlanNote=e.Message; task.ScheduledAt=null; task.AccountId=null; }
            }
        }
        var changed=await db.SaveChangesAsync(token); await tx.CommitAsync(token); return changed>0;
    }

    private static async Task<List<Placement>> ApplyPlanAsync(PublishingDb db, List<PublishTask> drafts,
        List<PublishTask> all, DateTime first, DateTime last, DateTime now, ScheduleOptions options, CancellationToken token)
    {
        var accounts = await db.Accounts.AsNoTracking().ToListAsync(token);
        var result = await Task.Run(() => PublishScheduler.Plan(drafts, accounts, all, first, last, now, options), token);
        var byId = drafts.ToDictionary(t => t.Id);
        foreach (var place in result)
        {
            var task = byId[place.TaskId];
            task.ScheduledAt = place.Time;
            task.AccountId = place.AccountId;
            task.NeedsLogin = place.NeedsLogin;
            task.PlanNote = place.Reason;
        }
        return result;
    }

    public async Task ReconcilePublishedAsync(Guid id, Guid accountId, string sha, System.Text.Json.JsonElement receipt, CancellationToken token=default)
    {
        await using var db=await factory.CreateDbContextAsync(token); await using var tx=await db.Database.BeginTransactionAsync(token);
        var task=await db.Tasks.SingleAsync(t=>t.Id==id,token); var account=await db.Accounts.SingleAsync(a=>a.Id==accountId,token);
        if (task.AccountId!=accountId || !string.Equals(task.VideoSha256,sha,StringComparison.OrdinalIgnoreCase) || task.Platform!=account.Platform) throw new InvalidOperationException("任务身份或 SHA 不符。");
        if (task.Status!="submitted_pending" && !(task.Status=="failed" && HasSubmissionEvidence(task.UploadEvidence))) throw new InvalidOperationException("该任务没有待核对的提交证据。");
        string Get(string key)=>receipt.TryGetProperty(key,out var value) && value.ValueKind==System.Text.Json.JsonValueKind.String ? value.GetString()! : "";
        var idValue=Get("work_id"); var url=Get("post_url");
        if (Get("status")!="found" || Get("title")!=task.Title || Get("platform_user_id")!=account.PlatformUserId || string.IsNullOrWhiteSpace(account.PlatformUserId) || account.LoginStatus!="ok" || account.Platform!="douyin" || !System.Text.RegularExpressions.Regex.IsMatch(idValue,@"^[0-9]{15,22}$") || !Uri.TryCreate(url,UriKind.Absolute,out var uri) || uri.Scheme!="https" || uri.Host!="www.douyin.com" || !uri.IsDefaultPort || uri.UserInfo.Length>0 || uri.AbsolutePath!="/video/"+idValue || uri.Query.Length>0 || uri.Fragment.Length>0) throw new InvalidOperationException("作品回执、账号身份或首方链接未能核实。");
        task.Status = "published";
        task.PostUrl = url;
        task.PublishedAt = ReceiptTime(receipt) ?? task.StartedAt ?? DateTime.Now;
        task.Error = "";
        task.PlanNote = "平台作品管理核对成功";
        var upload = string.IsNullOrWhiteSpace(task.UploadEvidence) ? new System.Text.Json.Nodes.JsonObject() :
            System.Text.Json.Nodes.JsonNode.Parse(task.UploadEvidence)?.AsObject() ?? new System.Text.Json.Nodes.JsonObject();
        upload["management_receipt"] = System.Text.Json.Nodes.JsonNode.Parse(receipt.GetRawText());
        upload["work_id"] = idValue;
        task.UploadEvidence = upload.ToJsonString();
        await db.SaveChangesAsync(token);await tx.CommitAsync(token);
    }

    internal static DateTime? ReceiptTime(System.Text.Json.JsonElement receipt)
    {
        return receipt.TryGetProperty("created_at", out var created) && created.ValueKind == System.Text.Json.JsonValueKind.Number &&
            created.TryGetInt64(out var seconds) && seconds is > 0 and <= 253402300799
            ? DateTimeOffset.FromUnixTimeSeconds(seconds).LocalDateTime : null;
    }

    internal static bool HasSubmissionEvidence(string evidence)
    {
        if (string.IsNullOrWhiteSpace(evidence)) return false;
        try
        {
            using var document = System.Text.Json.JsonDocument.Parse(evidence);
            return document.RootElement.ValueKind == System.Text.Json.JsonValueKind.Object &&
                ((document.RootElement.TryGetProperty("submit_clicked", out var clicked) && clicked.ValueKind == System.Text.Json.JsonValueKind.True) ||
                 (document.RootElement.TryGetProperty("submit_attempted", out var attempted) && attempted.ValueKind == System.Text.Json.JsonValueKind.True));
        }
        catch (System.Text.Json.JsonException) { return false; }
    }

    public async Task EditAsync(Guid id, Guid accountId, DateTime at, string title, string description, string tags, DateTime now,
        bool? directConnection = null, bool? isTest = null, bool? requirePublic = null)
    {
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var t = await db.Tasks.SingleAsync(t => t.Id == id);
        if (t.Status is not ("draft" or "failed" or "confirmed") || HasSubmissionEvidence(t.UploadEvidence)) throw new InvalidOperationException("当前状态无法调整。");
        if (directConnection == true && t.Platform != "douyin") throw new ArgumentException("只有抖音任务支持单次直连。");
        if (at < now || string.IsNullOrWhiteSpace(title)) throw new ArgumentException("请填写标题，并选择未来的时间。");
        var a = await db.Accounts.SingleAsync(a => a.Id == accountId);
        var prefs = await db.Preferences.SingleAsync();
        if (isTest.HasValue) t.IsTest = isTest.Value;
        if (requirePublic == true && t.Platform != "douyin") throw new ArgumentException("仅抖音支持验证公开范围。");
        if (requirePublic.HasValue) t.RequirePublic = requirePublic.Value;
        string? conflict = PublishScheduler.Conflict(t, a, at, await db.Tasks.AsNoTracking().Where(x => x.AccountId == accountId).ToListAsync(),
            ScheduleOptions.Parse(prefs.Windows, prefs.GapMinutes, prefs.DailyLimit, prefs.DouyinGapMinutes), ignoreDrafts: t.IsTest);
        if (conflict != null) throw new ArgumentException(conflict);
        t.Title = title.Trim(); t.Description = description.Trim(); t.Tags = tags.Trim(); t.ScheduledAt = at; t.AccountId = accountId;
        t.NeedsLogin = PublishScheduler.NeedsScan(a, at); t.PlanNote = ""; t.Status = "draft"; t.ConfirmedAt = null;
        t.AutoImported = false;
        if (directConnection.HasValue) t.DirectConnection = directConnection.Value;
        await db.SaveChangesAsync(); await tx.CommitAsync();
    }

    public async Task ConfirmAsync(IEnumerable<Guid> requested, DateTime now)
    {
        var ids = requested.Distinct().ToArray();
        if (ids.Length == 0) throw new ArgumentException("请选择已排期的草稿。");
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var all = await db.Tasks.ToListAsync();
        var accounts = await db.Accounts.ToDictionaryAsync(a => a.Id);
        var prefs = await db.Preferences.SingleAsync(); var options = ScheduleOptions.Parse(prefs.Windows, prefs.GapMinutes, prefs.DailyLimit, prefs.DouyinGapMinutes);
        var byId = all.ToDictionary(t => t.Id);
        var blockedWords = PublishCompliance.LoadBlocked();
        foreach (var id in ids)
        {
            if (!byId.TryGetValue(id, out var task) || task.Status != "draft" || task.ScheduledAt is not { } time ||
                time < now || task.AccountId is not { } aid || !accounts.TryGetValue(aid, out var a))
                throw new InvalidOperationException("只有已排到未来时间和账号的草稿才能确认。");
            var sameVideo = all.Where(x => x.Id != task.Id && x.Platform == task.Platform && task.VideoSha256.Length > 0 &&
                x.VideoSha256.Equals(task.VideoSha256, StringComparison.OrdinalIgnoreCase) &&
                (ids.Contains(x.Id) || x.Status is "confirmed" or "publishing" or "submitted_pending" or "verification_pending" or "published" or "failed")).ToList();
            if (sameVideo.Count >= prefs.AccountsPerPlatform || sameVideo.Any(x => x.AccountId == aid))
                throw new InvalidOperationException($"{task.Title}：该视频已达到同平台账号数限制或账号重复。");
            var issue = PublishScheduler.Conflict(task, a, time, all, options, ignoreDrafts: task.IsTest);
            if (issue != null) throw new InvalidOperationException($"{task.Title}：{issue}");
            PublishCompliance.CheckField("标题", task.Title, blockedWords);
            PublishCompliance.CheckField("描述", task.Description, blockedWords);
            PublishCompliance.CheckField("话题", task.Tags, blockedWords);
            await InboxPublishingCopy.RequireCurrentFactoryVoiceAsync(task, CancellationToken.None);
            task.Status = "confirmed"; task.ConfirmedAt = now; task.NeedsLogin = PublishScheduler.NeedsScan(a, time);
            task.AutoImported = false; // Explicit human confirmation is not an automatic task.
        }
        await db.SaveChangesAsync(); await tx.CommitAsync();
    }

    /// <summary>删除明确指定且从未确认、执行或发布的草稿；所有身份校验通过后一次提交。</summary>
    public async Task<int> DeleteDraftsAsync(IReadOnlyDictionary<Guid, string> expectedSha256)
    {
        if (expectedSha256.Count == 0) throw new ArgumentException("请选择需要删除的草稿。");
        if (expectedSha256.Values.Any(s => s.Length != 64 || !s.All(Uri.IsHexDigit))) throw new ArgumentException("每项必须提供完整 SHA-256。");
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var ids = expectedSha256.Keys.ToArray();
        var rows = await db.Tasks.Where(t => ids.Contains(t.Id)).ToListAsync();
        if (rows.Count != ids.Length || rows.Any(t => t.Status != "draft" || t.ConfirmedAt != null || t.StartedAt != null || t.PublishedAt != null ||
            !string.IsNullOrEmpty(t.PostUrl) || !string.Equals(t.VideoSha256, expectedSha256[t.Id], StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException("草稿状态、发布记录或 SHA 不符；未删除任何任务。");
        db.Tasks.RemoveRange(rows);
        await db.SaveChangesAsync(); await tx.CommitAsync(); return rows.Count;
    }

    public async Task RetryAndConfirmAsync(Guid id, DateTime now)
    {
        await RetryFailedAsync(id);
        await using var db = await factory.CreateDbContextAsync();
        var prefs = await db.Preferences.AsNoTracking().SingleAsync();
        var planned = await PlanAsync([id], now.Date, DateTime.MaxValue.Date.AddDays(-1), prefs.Windows, prefs.GapMinutes, now, false);
        if (planned.Single().Time == null) throw new InvalidOperationException("任务已恢复为草稿，但没有可用账号或发布时间。");
        await ConfirmAsync([id], now);
    }

    public async Task WithdrawAsync(IEnumerable<Guid> requested)
    {
        var ids = requested.Distinct().ToArray();
        if (ids.Length == 0) throw new ArgumentException("请选择需要撤回的任务。");
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var rows = await db.Tasks.Where(t => ids.Contains(t.Id)).ToListAsync();
        if (rows.Count != ids.Length || rows.Any(t => t.Status is not ("draft" or "confirmed" or "failed") || HasSubmissionEvidence(t.UploadEvidence)))
            throw new InvalidOperationException("仅可撤回草稿、已确认或失败的任务。");
        foreach (var t in rows) { t.Status = "withdrawn"; t.ConfirmedAt = null; }
        await db.SaveChangesAsync(); await tx.CommitAsync();
    }
}

