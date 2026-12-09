using System.IO;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Content;
using MixCut.Utilities;
using Serilog;

namespace MixCut.Services.Publishing;

public sealed class PublishRunner(IDbContextFactory<PublishingDb> factory, AccountService accounts,
    IPublishTransport transport, TimeProvider clock, string? evidenceDirectory = null)
{
    private readonly SemaphoreSlim _serial = new(1, 1);
    private readonly Dictionary<Guid, DateTime> _nextReceiptCheck = new();
    private void ReportProgress(Guid task, string line)
    {
        if (!line.StartsWith("EVENT {", StringComparison.Ordinal) || line.Length > 2048) return;
        try {
            using var doc=JsonDocument.Parse(line.Substring(6));
            if (!doc.RootElement.TryGetProperty("stage",out var stage) || stage.ValueKind!=JsonValueKind.String) return;
            long ms = 0;
            if (doc.RootElement.TryGetProperty("elapsed_ms",out var elapsed) && (!elapsed.TryGetInt64(out ms) || ms<0)) return;
            if (stage.GetString() == "captcha_required") Notice?.Invoke("抖音需要人工验证，后台操作已暂停。");
            if (stage.GetString() == "captcha_resolved") Notice?.Invoke("抖音验证已完成，任务继续执行。");
            if (stage.GetString() == "captcha_pending") Notice?.Invoke("抖音验证尚未完成，任务等待处理。");
            var dir=evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory,"发布"); Directory.CreateDirectory(dir);
            string? Safe(string key) => doc.RootElement.TryGetProperty(key,out var v) && v.ValueKind==JsonValueKind.String && v.GetString() is string value && value.Length<=160 && !value.Any(char.IsControl) ? value : null;
            double? percent=doc.RootElement.TryGetProperty("percent",out var pc) && pc.ValueKind==JsonValueKind.Number && pc.TryGetDouble(out var number) && number>=0 && number<=100 ? number : null;
            File.AppendAllText(Path.Combine(dir,$"{task:N}-progress.jsonl"),JsonSerializer.Serialize(new {task,at=DateTimeOffset.UtcNow,stage=stage.GetString(),elapsed_ms=ms,percent,detail=Safe("detail"),value=Safe("value")})+Environment.NewLine);
            Progress?.Invoke(line);
        } catch (JsonException) { }
    }

    public async Task<PublishingReply> PrepareOnlyAsync(Guid taskId, Guid accountId, string sha, CancellationToken token)
    {
        if (sha.Length!=64 || !sha.All(Uri.IsHexDigit)) throw new ArgumentException("需要完整 SHA256");
        PublishingReply? result=null;
        var used=await accounts.TryUseAccountAsync(accountId,async () => {
            await using var db=await factory.CreateDbContextAsync(token);
            var prefs=await db.Preferences.AsNoTracking().SingleAsync(token);
            if (prefs.AutoPublishEnabled) throw new InvalidOperationException("准备测试前必须关闭自动发布。");
            var t=await db.Tasks.AsNoTracking().SingleAsync(x=>x.Id==taskId,token);
            var a=await db.Accounts.AsNoTracking().SingleAsync(x=>x.Id==accountId,token);
            if (t.AccountId!=accountId || t.Platform!=a.Platform || !string.Equals(t.VideoSha256,sha,StringComparison.OrdinalIgnoreCase) || t.Status is not ("draft" or "confirmed")) throw new InvalidOperationException("任务、账号、状态或 SHA 不匹配。");
            if (a.Paused || a.LoginStatus!="ok") throw new InvalidOperationException("账号未登录或已暂停。");
            await using var file=File.OpenRead(t.VideoPath);
            if (!string.Equals(Convert.ToHexString(await System.Security.Cryptography.SHA256.HashDataAsync(file,token)),sha,StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("成片 SHA 已变化。");
            if (t.Platform == "douyin")
            {
                int waitGap=Math.Max(prefs.DouyinGapMinutes,Math.Max(prefs.GapMinutes,a.GapMinutesOverride ?? 0));
                var existing=await db.Tasks.AsNoTracking().Where(x=>x.AccountId==accountId && (x.Status=="published" || x.Status=="publishing" || x.Status=="submitted_pending" || x.Status=="verification_pending")).ToListAsync(token);
                var last=existing.Select(x=>x.PublishedAt ?? x.StartedAt).Append(a.LastDouyinPrepareAt).Where(x=>x.HasValue).Max();
                if (existing.Any(x=>x.Status is "publishing" or "submitted_pending" or "verification_pending") || last is DateTime at && Now < at.AddMinutes(waitGap))
                {
                    result=new PublishingReply(false,JsonSerializer.SerializeToElement(new { waiting=true, retry_at=last?.AddMinutes(waitGap) }),"同账号任务或间隔尚未就绪，等待中。");
                    return true;
                }
            }
            var login=await accounts.AuthenticateCoreAsync(accountId,false,token,directConnection:t.DirectConnection && t.Platform=="douyin");
            if (AccountService.VerificationPending(login)) { await StopPreparationAsync(taskId, accountId, login, token); result=login; return true; }
            if (login.LoggedIn!=true) throw new InvalidOperationException("账号身份未通过验证。");
            await using var fresh=await factory.CreateDbContextAsync(token);
            if ((await fresh.Preferences.AsNoTracking().SingleAsync(token)).AutoPublishEnabled) throw new InvalidOperationException("自动发布已启用，停止准备。");
            var command=new List<string>{"upload","--platform",t.Platform,"--account",accountId.ToString("N"),"--file",t.VideoPath,"--title",t.Title,"--desc",t.Description,"--tags",t.Tags,"--prepare-only"};
            if (t.Platform == "douyin")
            {
                var history=await fresh.Tasks.AsNoTracking().Where(x=>x.AccountId==accountId && (x.Status=="published" || x.Status=="publishing" || x.Status=="submitted_pending" || x.Status=="verification_pending")).ToListAsync(token);
                var currentPrefs=await fresh.Preferences.AsNoTracking().SingleAsync(token);
                int gap=Math.Max(currentPrefs.DouyinGapMinutes,Math.Max(currentPrefs.GapMinutes,a.GapMinutesOverride ?? 0));
                var last=history.Select(x=>x.PublishedAt ?? x.StartedAt).Append(a.LastDouyinPrepareAt).Where(x=>x.HasValue).Max();
                if (history.Any(x=>x.Status is "publishing" or "submitted_pending" or "verification_pending") || last is DateTime at && Now < at.AddMinutes(gap))
                {
                    result=new PublishingReply(false,JsonSerializer.SerializeToElement(new { waiting=true, retry_at=last?.AddMinutes(gap) }),"同账号任务或间隔尚未就绪，等待中。");
                    return true;
                }
                int reserved=await fresh.Accounts.Where(x=>x.Id==accountId && (x.LastDouyinPrepareAt==null || x.LastDouyinPrepareAt<=Now.AddMinutes(-gap)))
                    .ExecuteUpdateAsync(s=>s.SetProperty(x=>x.LastDouyinPrepareAt,Now),token);
                if (reserved!=1) { result=new PublishingReply(false,JsonSerializer.SerializeToElement(new { waiting=true }),"同账号间隔尚未到期，等待中。"); return true; }
                if (t.DirectConnection) command.Add("--direct");
            }
            var evidence=evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory,"发布"); Directory.CreateDirectory(evidence);
            command.AddRange(["--screenshot",Path.Combine(evidence,$"{taskId:N}-prepare.png"),"--ai-declaration",PublishPlatforms.AiDeclarationEnabled(prefs,t.Platform) ? "on" : "off"]);
            if (t.RequirePublic) command.Add("--require-public");
            if (!string.IsNullOrWhiteSpace(a.PlatformUserId)) command.AddRange(["--expected-user-id",a.PlatformUserId]);
            result=await ExecuteUploadAsync(command,new InlineProgress(line=>ReportProgress(taskId,line)),token);
            if (AccountService.VerificationPending(result)) { await StopPreparationAsync(taskId, accountId, result, token); return true; }
            if (!result.Ok || result.Data.ValueKind!=JsonValueKind.Object || !result.Data.TryGetProperty("prepared",out var prepared) || prepared.ValueKind!=JsonValueKind.True || !result.Data.TryGetProperty("published",out var sent) || sent.ValueKind!=JsonValueKind.False) throw new InvalidOperationException("准备模式未返回有效的未发布回执："+result.Error);
            var dir=evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory,"发布"); Directory.CreateDirectory(dir);
            await File.WriteAllTextAsync(Path.Combine(dir,$"{taskId:N}-prepare.json"),JsonSerializer.Serialize(new {taskId,accountId,sha,at=DateTimeOffset.UtcNow,receipt=result.Data}),token);
            return true;
        },token);
        if (!used || result==null) throw new InvalidOperationException("账号正忙，未执行准备。");
        return result;
    }

    private async Task StopPreparationAsync(Guid taskId, Guid accountId, PublishingReply outcome, CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        var task = await db.Tasks.SingleOrDefaultAsync(t => t.Id == taskId && t.AccountId == accountId &&
            (t.Status == "draft" || t.Status == "confirmed"), token);
        if (task is null) return;
        task.Status = "verification_pending";
        task.Error = outcome.Error;
        task.UploadEvidence = outcome.Data.GetRawText();
        if (outcome.Text("verification_screenshot") is string proof && File.Exists(proof)) task.Screenshot = proof;
        await db.SaveChangesAsync(token);
        Notice?.Invoke("抖音需要人工验证，只上传测试已停在待处理。");
        Changed?.Invoke();
    }

    public event Action<string>? Notice;
    public event Action<string>? Progress;
    public event Action? Changed;
    private DateTime Now => clock.GetLocalNow().DateTime;

    public async Task PollPendingAsync(CancellationToken token)
    {
        await using var db=await factory.CreateDbContextAsync(token);
        var pending=await db.Tasks.AsNoTracking().Where(t=>t.Status=="submitted_pending" && t.AccountId!=null).ToListAsync(token);
        foreach (var id in _nextReceiptCheck.Keys.Except(pending.Select(t => t.Id)).ToArray()) _nextReceiptCheck.Remove(id);
        foreach (var task in pending)
        {
            if (_nextReceiptCheck.TryGetValue(task.Id, out var next) && next > Now) continue;
            var submittedAt = ReadSubmissionTime(task) ?? task.StartedAt;
            bool initial = submittedAt is DateTime started && Now < started.AddMinutes(5);
            _nextReceiptCheck[task.Id] = initial ? Now.AddSeconds(20) : Now.AddMinutes(2);
            var accountId=task.AccountId!.Value;
            try {
                await accounts.TryUseAccountAsync(accountId,async () => {
                    await using var current=await factory.CreateDbContextAsync(token);
                    var account=await current.Accounts.AsNoTracking().SingleAsync(a=>a.Id==accountId,token);
                    if (string.IsNullOrWhiteSpace(account.PlatformUserId)) return false;
                    List<string> command = ["check","--platform",task.Platform,"--account",accountId.ToString("N"),"--find-title",task.Title,
                        "--find-description",task.Description,"--expected-user-id",account.PlatformUserId];
                    if (task.StartedAt is DateTime postedAfter)
                        command.AddRange(["--posted-after",new DateTimeOffset(DateTime.SpecifyKind(postedAfter,DateTimeKind.Local)).ToUnixTimeSeconds().ToString()]);
                    if (ReadReportedWorkId(task.UploadEvidence) is string workId) command.AddRange(["--expect-work-id",workId]);
                    var reply=await transport.ExecuteAsync(command,TimeSpan.FromSeconds(initial ? 30 : 60),null,token);
                    if (reply.LoggedIn!=true || reply.Text("platform_user_id")!=account.PlatformUserId ||
                        reply.Data.ValueKind!=JsonValueKind.Object || !reply.Data.TryGetProperty("receipt",out var receipt) ||
                        receipt.ValueKind!=JsonValueKind.Object || !receipt.TryGetProperty("status",out var status) || status.GetString()!="found") return false;
                    var node=System.Text.Json.Nodes.JsonNode.Parse(receipt.GetRawText())!.AsObject(); node["platform_user_id"]=account.PlatformUserId;
                    await new PublishQueue(factory).ReconcilePublishedAsync(task.Id,accountId,task.VideoSha256,JsonSerializer.SerializeToElement(node),token); Changed?.Invoke(); return true;
                },token);
            } catch (Exception ex) when (!token.IsCancellationRequested) { Log.Information(ex,"Pending task {Task} awaits reconciliation",task.Id); }
        }
    }

    internal static string? ReadReportedWorkId(string evidence)
    {
        if (string.IsNullOrEmpty(evidence)) return null;
        try
        {
            using var document = JsonDocument.Parse(evidence);
            return document.RootElement.ValueKind == JsonValueKind.Object &&
                document.RootElement.TryGetProperty("work_id", out var value) && value.ValueKind == JsonValueKind.String
                ? value.GetString() : null;
        }
        catch (JsonException) { return null; }
    }

    private DateTime? ReadSubmissionTime(PublishTask task)
    {
        if (task.StartedAt is not DateTime start) return null;
        var file = Path.Combine(evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory,"发布"), $"{task.Id:N}-progress.jsonl");
        if (!File.Exists(file)) return null;
        foreach (var line in File.ReadLines(file))
        {
            try
            {
                using var entry = JsonDocument.Parse(line);
                if (entry.RootElement.TryGetProperty("stage", out var stage) &&
                    stage.GetString() is "submit_clicked" or "submit_attempted" &&
                    entry.RootElement.TryGetProperty("at", out var at) && at.TryGetDateTimeOffset(out var timestamp) &&
                    timestamp >= new DateTimeOffset(DateTime.SpecifyKind(start, DateTimeKind.Local))) return timestamp.LocalDateTime;
            }
            catch (JsonException) { }
        }
        return null;
    }

    private bool VerificationWasPending(PublishTask task)
    {
        if (task.StartedAt is not DateTime start) return false;
        var file=Path.Combine(evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory,"发布"),$"{task.Id:N}-progress.jsonl");
        if (!File.Exists(file)) return false;
        bool pending=false;
        foreach (var line in File.ReadLines(file))
        {
            try {
                using var entry=JsonDocument.Parse(line);
                if (!entry.RootElement.TryGetProperty("at",out var at) || !at.TryGetDateTimeOffset(out var timestamp) ||
                    timestamp < new DateTimeOffset(DateTime.SpecifyKind(start,DateTimeKind.Local))) continue;
                if (!entry.RootElement.TryGetProperty("stage",out var stage)) continue;
                if (stage.GetString() is "captcha_required" or "captcha_pending") pending=true;
                else if (stage.GetString()=="captcha_resolved") pending=false;
            } catch (JsonException) { }
        }
        return pending;
    }

    public async Task RecoverAsync(CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        var stale = await db.Tasks.Where(t => t.Status == "publishing").ToListAsync(token);
        foreach (var t in stale)
        {
            bool submitted = PublishQueue.HasSubmissionEvidence(t.UploadEvidence) || ReadSubmissionTime(t) != null;
            bool verification = !submitted && VerificationWasPending(t);
            t.Status = submitted ? "submitted_pending" : verification ? "verification_pending" : "failed";
            t.Error = submitted ? "已提交，核对中" : verification ? "等待人工验证" : "程序中断";
            // Interrupted publication is uncertain and requires reconciliation; it is not an account strike.
        }
        await db.SaveChangesAsync(token); await tx.CommitAsync(token);
        if (stale.Count > 0) { Notice?.Invoke($"{stale.Count} 条发布任务在上次退出时中断，请核对平台记录。"); Changed?.Invoke(); }
    }

    public async Task<bool> RunOneAsync(CancellationToken token)
    {
        if (!await _serial.WaitAsync(0, token)) return false;
        try
        {
            await using var db = await factory.CreateDbContextAsync(token);
            var now = Now;
            var due = await db.Tasks.AsNoTracking()
                .Where(t => t.Status == "confirmed" && t.ConfirmedAt != null && t.AccountId != null && t.ScheduledAt <= now)
                .OrderBy(t => t.ScheduledAt).ThenBy(t => t.CreatedAt)
                .Select(t => new { t.Id, Account = t.AccountId!.Value }).ToListAsync(token);
            foreach (var t in due)
                if (await accounts.TryUseAccountAsync(t.Account, () => RunClaimedAsync(t.Id, t.Account, token), token)) return true;
            return false;
        }
        finally { _serial.Release(); }
    }

    private async Task<PublishTask?> ClaimAsync(Guid id, Guid accountId, CancellationToken token)
    {
        await using var db = await factory.CreateDbContextAsync(token);
        await using var tx = await db.Database.BeginTransactionAsync(token);
        var t = await db.Tasks.SingleOrDefaultAsync(t => t.Id == id, token);
        var a = await db.Accounts.FindAsync([accountId], token);
        var now = Now;
        if (t?.Status != "confirmed" || t.ConfirmedAt == null || t.AccountId != accountId ||
            !t.ScheduledAt.HasValue || t.ScheduledAt > now || a == null || a.Paused ||
            await db.Tasks.AnyAsync(x => x.Status == "publishing" || (x.AccountId == accountId && x.Status == "verification_pending"), token)) return null;
        var history = await db.Tasks.AsNoTracking().Where(x => x.AccountId == accountId && x.Status == "published").ToListAsync(token);
        var prefs = await db.Preferences.SingleAsync(token);
        if (t.AutoImported && (!prefs.AutoPublishEnabled || await db.RetractedBatches.AnyAsync(b => b.BatchKey == t.BatchKey, token))) return null;
        if (t.AutoImported && PublishInbox.IsExcluded(await PublishInbox.ReadBaselineAsync(db, token), t.VideoPath, t.VideoSha256)) return null;
        var rule = ScheduleOptions.Parse(prefs.Windows, prefs.GapMinutes, prefs.DailyLimit, prefs.DouyinGapMinutes);
        if (PublishScheduler.Conflict(t, a, now, history, rule, checkWindow: false, requireKnownLogin: true) != null) return null;
        t.Status = "publishing"; t.StartedAt = now; t.Error = ""; t.Screenshot = ""; t.PostUrl = "";
        await db.SaveChangesAsync(token); await tx.CommitAsync(token);
        return t;
    }

    private async Task<bool> RunClaimedAsync(Guid id, Guid accountId, CancellationToken token)
    {
        var t = await ClaimAsync(id, accountId, token);
        if (t == null) return false;
        Changed?.Invoke();
        string shot = Path.Combine(evidenceDirectory ?? Path.Combine(AppPaths.LogDirectory, "发布"), $"{t.Id:N}-{Guid.NewGuid():N}.png");
        PublishingReply outcome;
        bool authenticationLost = false;
        try
        {
            if (!File.Exists(t.VideoPath)) throw new IOException("成片文件缺失。");
            await using var confirmedFile = new FileStream(t.VideoPath, FileMode.Open, FileAccess.Read, FileShare.Read, 81920, true);
            var digest = Convert.ToHexString(await System.Security.Cryptography.SHA256.HashDataAsync(confirmedFile, token));
            if (!string.Equals(digest, t.VideoSha256, StringComparison.OrdinalIgnoreCase))
                throw new IOException("成片内容已变更，请重新导入并确认。");
            ReferenceMedia.CheckFiles([t.VideoPath]);
            await InboxPublishingCopy.RequireCurrentFactoryVoiceAsync(t, token);
            if (t.AutoImported && ReferenceMedia.Workspace() is { } root)
            {
                var copy = await InboxPublishingCopy.LoadAsync(root, new(t.VideoPath, t.BatchKey, t.Title, t.Tags,
                    t.VideoSha256, t.ContentType), true, token);
                if (copy.CopyIssue.Length > 0 || copy.PublishTextHash != t.PublishTextHash || copy.SourceApprovalId != t.SourceApprovalId)
                    throw new InvalidOperationException(copy.CopyIssue.Length > 0 ? copy.CopyIssue : "成片最新审批或发布资料已发生变化。");
            }
            bool direct = t.DirectConnection && t.Platform == "douyin";
            var login = await accounts.AuthenticateCoreAsync(accountId, false, token, shot, direct);
            if (AccountService.VerificationPending(login)) outcome = login;
            else if (login.LoggedIn != true) { authenticationLost = true; outcome = PublishingReply.Failed(login.LoggedIn == false ? "需要扫码" : login.Error); }
            else
            {
                var progress = new InlineProgress(line =>
                {
                    ReportProgress(id,line);
                    if (line == "EVENT sms_required") Notice?.Invoke("请在弹出的浏览器窗口里输入验证码（最长等待 10 分钟）。");
                    if (line == "EVENT xhs_scan_required") Notice?.Invoke("请用已登录的小红书 App 扫描发布窗口中的安全二维码（最长等待 10 分钟）。");
                });
                List<string> command = ["upload", "--platform", t.Platform, "--account", accountId.ToString("N"),
                    "--file", t.VideoPath, "--title", t.Title, "--desc", t.Description, "--tags", t.Tags, "--screenshot", shot];
                if (t.Platform is "douyin" or "xiaohongshu")
                {
                    var platformId = login.Text("platform_user_id");
                    if (string.IsNullOrWhiteSpace(platformId)) throw new InvalidOperationException("未核实平台账号身份，不能上传。");
                    command.AddRange(["--expected-user-id", platformId]);
                }
                await using var current = await factory.CreateDbContextAsync(token);
                var settings = await current.Preferences.AsNoTracking().SingleAsync(token);
                if (t.AutoImported && !settings.AutoPublishEnabled) throw new InvalidOperationException("自动发布已暂停，尚未上传。");
                await InboxPublishingCopy.RequireCurrentFactoryVoiceAsync(t, token);
                command.AddRange(["--ai-declaration", PublishPlatforms.AiDeclarationEnabled(settings, t.Platform) ? "on" : "off"]);
                if (direct) command.Add("--direct");
                if (t.RequirePublic) command.Add("--require-public");
                outcome = await ExecuteUploadAsync(command, progress, token, t.AutoImported);
                authenticationLost = !outcome.Ok && outcome.Data.ValueKind == JsonValueKind.Object &&
                    outcome.Data.TryGetProperty("authentication_lost", out var authLost) && authLost.ValueKind == JsonValueKind.True;
                if (outcome.Ok && !(outcome.Data.ValueKind == JsonValueKind.Object &&
                    outcome.Data.TryGetProperty("published", out var sent) && sent.ValueKind == JsonValueKind.True))
                    outcome = outcome with { Ok = false, Error = "平台未返回发布确认。" };
            }
        }
        catch (OperationCanceledException) { outcome = PublishingReply.Failed("程序中断"); }
        catch (Exception ex) { Log.Warning(ex, "Publish task {Task} stopped", id); outcome = PublishingReply.Failed(ex.GetBaseException().Message); }
        await using var db = await factory.CreateDbContextAsync();
        await using var tx = await db.Database.BeginTransactionAsync();
        var row = await db.Tasks.SingleAsync(x => x.Id == id);
        if (outcome.Data.ValueKind == System.Text.Json.JsonValueKind.Object) row.UploadEvidence = outcome.Data.GetRawText();
        if (row.Status != "publishing") throw new InvalidOperationException("任务执行状态已改变，请核对平台记录。");
        var account = await db.Accounts.FindAsync(accountId);
        if (outcome.Ok)
        {
            row.Status = "published";
            row.PublishedAt = outcome.Data.TryGetProperty("management", out var management) && management.ValueKind == JsonValueKind.Object
                ? PublishQueue.ReceiptTime(management) ?? Now : Now;
            row.PostUrl = outcome.Text("post_url") ?? "";
            if (outcome.Data.TryGetProperty("form", out var form) && form.ValueKind == JsonValueKind.Object)
            {
                if (form.TryGetProperty("pending_items", out var items) && items.ValueKind == JsonValueKind.Array)
                    row.PlanNote = string.Join("、", items.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String)
                        .Select(x => x.GetString()).Where(s => !string.IsNullOrWhiteSpace(s)));
                if (form.TryGetProperty("screenshot", out var proof) && proof.ValueKind == JsonValueKind.String
                    && File.Exists(proof.GetString())) row.Screenshot = proof.GetString()!;
            }
            if (account != null) account.ConsecutiveFailures = 0;
        }
        else if (PublishQueue.HasSubmissionEvidence(row.UploadEvidence) || ReadSubmissionTime(row) != null)
        {
            row.Status = "submitted_pending";
            row.Error = "已提交，核对中";
        }
        else if (AccountService.VerificationPending(outcome))
        {
            row.Status = "verification_pending";
            row.Error = "等待人工验证" + (outcome.Text("verification_phase") is string phase && phase.Length > 0 ? "（"+phase+"）" : "");
            string? verificationShot = outcome.Text("verification_screenshot");
            if (!string.IsNullOrWhiteSpace(verificationShot) && File.Exists(verificationShot)) row.Screenshot=verificationShot;
        }
        else if (authenticationLost)
        {
            row.Status = row.AutoImported ? "draft" : "confirmed"; row.Error = outcome.Error;
            row.StartedAt = null; row.NeedsLogin = true;
            if (row.AutoImported) { row.AccountId = null; row.ScheduledAt = null; row.ConfirmedAt = null; }
        }
        else
        {
            row.Status = "failed"; row.Error = outcome.Error;
            if (File.Exists(shot)) row.Screenshot = shot;
            if (account != null && outcome.Data.ValueKind == JsonValueKind.Object &&
                outcome.Data.TryGetProperty("account_abnormal", out var abnormal) && abnormal.ValueKind == JsonValueKind.True) RecordFailure(account);
        }
        await db.SaveChangesAsync(); await tx.CommitAsync();
        Notice?.Invoke(outcome.Ok ? $"已发布「{row.Title}」。{row.PlanNote}" : $"「{row.Title}」{row.StatusLabel}：{row.Error}" +
            (account?.Paused == true ? "；账号已暂停。" : ""));
        Changed?.Invoke(); return true;
    }

    private static void RecordFailure(PublishAccount account)
    {
        account.ConsecutiveFailures++;
        if (account.ConsecutiveFailures >= 2) account.Paused = true;
    }

    private async Task<PublishingReply> ExecuteUploadAsync(List<string> command, IProgress<string> progress, CancellationToken token, bool requiresAuto = false)
    {
        var reply = await transport.ExecuteAsync(command, TimeSpan.FromMinutes(15), progress, token);
        if (AccountService.VerificationPending(reply) || reply.Ok || reply.Data.ValueKind != JsonValueKind.Object
            || !reply.Data.TryGetProperty("foreground_required", out var gate) || gate.ValueKind != JsonValueKind.True
            || !reply.Data.TryGetProperty("submit_attempted", out var attempted) || attempted.ValueKind != JsonValueKind.False)
            return reply;
        if (command[2] == "douyin")
            return reply with
            {
                Error = "抖音要求人工验证，任务已停在待处理。",
                Data = JsonSerializer.SerializeToElement(new {
                    verification_pending = true, verification_phase = "发布",
                    verification_screenshot = reply.Text("screenshot"), submit_attempted = false
                })
            };
        token.ThrowIfCancellationRequested();
        bool preparing = command.Contains("--prepare-only");
        await using var db = await factory.CreateDbContextAsync(token);
        bool auto = (await db.Preferences.AsNoTracking().SingleAsync(token)).AutoPublishEnabled;
        if (preparing && auto || requiresAuto && !auto) return reply;
        Notice?.Invoke("平台要求人工验证。请在即将出现的浏览器窗口完成验证，任务会接着执行。");
        return await transport.ExecuteAsync([.. command, "--foreground"], TimeSpan.FromMinutes(15), progress, token);
    }

    private sealed class InlineProgress(Action<string> send) : IProgress<string>
    {
        public void Report(string message) => send(message);
    }
}


