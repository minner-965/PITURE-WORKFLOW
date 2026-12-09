using System.Text.Json;
using System.IO;
using Microsoft.EntityFrameworkCore;
using MixCut.Services.Publishing;
using MixCut.Services.Export;
using MixCut.Services.Dubbing;
using MixCut.Data;
using MixCut.Models;
using System.Security.Cryptography;
using MixCut.Services.VideoProcessing;
using Microsoft.Extensions.Logging.Abstractions;
using MixCut.Utilities;
using MixCut.Views;
using System.Text.Json.Nodes;

if (args.Length > 0 && args[0] == "--setup") {
    Console.OutputEncoding = System.Text.Encoding.UTF8;
    Environment.ExitCode = SetupCommand.Run(args);
    return;
}

if (args.Length == 1 && args[0] == "--feishu-review") {
    Console.InputEncoding = System.Text.Encoding.UTF8; Console.OutputEncoding = System.Text.Encoding.UTF8;
    try {
        var request = JsonNode.Parse(await Console.In.ReadToEndAsync())?.AsObject() ?? throw new InvalidDataException("请求格式无效。");
        if (request.ContainsKey("app_secret") || request.ContainsKey("clear_secret"))
            throw new ArgumentException("请在 MixCut 设置中管理飞书 App Secret。");
        var response = await MixCut.Services.Content.FeishuNativeBridge.RunAsync(new AppSettings(), request, CancellationToken.None);
        Console.WriteLine(new JsonObject { ["result"] = response.DeepClone() }.ToJsonString());
    } catch (Exception ex) { Console.WriteLine(JsonSerializer.Serialize(new { error = ex is ArgumentException or InvalidOperationException ? ex.Message : "飞书操作未完成，请检查配置和网络。" })); Environment.ExitCode = 1; }
    return;
}

if (args.Length == 1 && args[0] == "--script-pipeline") {
    Console.InputEncoding = System.Text.Encoding.UTF8;
    Console.OutputEncoding = System.Text.Encoding.UTF8;
    try {
        var request = JsonNode.Parse(await Console.In.ReadToEndAsync())?.AsObject() ?? throw new InvalidDataException("请求格式无效。");
        if (request["action"]?.ToString() != "v2-pipeline-step" || request.ContainsKey("app_secret"))
            throw new ArgumentException("仅支持运行文案出片队列。");
        var settings = new AppSettings();
        var providers = new MixCut.Services.AI.AIProviderManager(settings, NullLoggerFactory.Instance);
        var ffmpeg = new FFmpegRunner(NullLogger<FFmpegRunner>.Instance);
        var scenes = new MixCut.Services.SceneDetection.SceneDetectionService(ffmpeg,
            NullLogger<MixCut.Services.SceneDetection.SceneDetectionService>.Instance);
        var asr = new MixCut.Services.ASR.ASRService(ffmpeg, NullLogger<MixCut.Services.ASR.ASRService>.Instance);
        var content = new MixCut.Services.Content.BenchmarkAnalysisService(settings, providers, scenes, asr, ffmpeg);
        var result = await content.Bridge.RunAsync(request,
            message => Console.Error.WriteLine(message), CancellationToken.None);
        Console.WriteLine(new JsonObject { ["result"] = result }.ToJsonString());
    } catch (Exception ex) {
        Console.WriteLine(JsonSerializer.Serialize(new { error = ex.Message }));
        Environment.ExitCode = 1;
    }
    return;
}

if (args.Length == 1 && args[0] == "--writing-ai") {
    Console.InputEncoding = System.Text.Encoding.UTF8; Console.OutputEncoding = System.Text.Encoding.UTF8;
    try {
        using var request = JsonDocument.Parse(await Console.In.ReadToEndAsync());
        var settings = new AppSettings();
        if (!Enum.GetValues<MixCut.Services.AI.AIProviderType>().Any(settings.HasApiKey)) throw new InvalidOperationException("请在设置中配置 AI 服务。");
        var manager = new MixCut.Services.AI.AIProviderManager(settings, NullLoggerFactory.Instance);
        var selected = settings.HasApiKey(settings.ActiveProvider) ? settings.ActiveProvider : Enum.GetValues<MixCut.Services.AI.AIProviderType>().First(settings.HasApiKey);
        var provider = manager.CreateProvider(selected);
        var answer = await provider.GenerateTextAsync(request.RootElement.GetProperty("prompt").GetString()!, CancellationToken.None);
        Console.WriteLine(JsonSerializer.Serialize(new { answer, provider = selected.ToString(), model = settings.SelectedModel(selected) }));
    } catch (Exception ex) { Console.WriteLine(JsonSerializer.Serialize(new { error = ex.Message })); Environment.ExitCode = 1; }
    return;
}

Console.InputEncoding = System.Text.Encoding.UTF8;
Console.OutputEncoding = System.Text.Encoding.UTF8;
try {
    using var doc = JsonDocument.Parse(await Console.In.ReadToEndAsync());
    var p = doc.RootElement;
    string Get(string key, string fallback="") => p.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : fallback;
    bool Flag(string key) => p.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.True;
    var action = Get("action");
    if (AppSettings.IsColleague && action is not ("runtime-paths" or "creative-controls-test" or "migrate" or "project-schemes" or "project-timeline" or "project-export"))
        throw new InvalidOperationException("同事模式下发布、平台账号和收件命令已停用。");
    var dbPath = Get("database", AppPaths.DatabaseFile);
    if (!File.Exists(dbPath) && Get("action") != "project-create-acceptance" && Get("action") != "creative-controls-test" && Get("action") != "runtime-paths") throw new FileNotFoundException("MixCut database does not exist", dbPath);
    var options = new DbContextOptionsBuilder<PublishingDb>().UseSqlite(new Microsoft.Data.Sqlite.SqliteConnectionStringBuilder { DataSource=dbPath }.ToString(), s=>s.MigrationsHistoryTable("__MixCutPublishingMigrations")).Options;
    var factory = new Factory(options); var queue = new PublishQueue(factory);
    object result;
    if (action == "runtime-paths") {
        result = new { root=AppPaths.Root, database=dbPath, sidecar=Path.Combine(AppPaths.Root,"sidecar") };
    } else if (action == "creative-controls-test") {
        var entries = JsonNode.Parse(await File.ReadAllTextAsync(Get("input")))?["result"]?["v2_library"] as JsonArray ?? throw new InvalidDataException("缺少来源列表");
        object? outcome=null; Exception? failure=null;
        var thread=new Thread(()=>{try { outcome=ContentProductionView.VerifyCreativeControls(entries); } catch(Exception ex) {failure=ex;} });
        thread.SetApartmentState(ApartmentState.STA); thread.Start(); thread.Join();
        if(failure!=null) throw new InvalidOperationException("WPF 控件测试失败",failure);
        result=outcome!;
    } else if (action == "project-create-acceptance") {
        if (!p.TryGetProperty("database",out _) || File.Exists(dbPath) || !Path.GetFileName(dbPath).Equals("mixcut-02-real-isolated.db",StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("验收项目必须使用明确指定的新隔离数据库。");
        var root=JsonDocument.Parse(await File.ReadAllTextAsync(Get("request"))).RootElement;
        var projectOptions=new DbContextOptionsBuilder<MixCutDbContext>().UseSqlite(new Microsoft.Data.Sqlite.SqliteConnectionStringBuilder { DataSource=dbPath }.ToString()).Options;
        await using var db=new MixCutDbContext(projectOptions); await db.Database.EnsureCreatedAsync();
        var project=new Project { Name=root.GetProperty("name").GetString()!, CustomPrompt="真实02参考实拍与原配音的隔离验收副本" };
        var scheme=new MixScheme { Name="02 真实镜头原声与配音", Project=project, SchemeIndex="scheme_001" };
        int index=0;
        foreach(var item in root.GetProperty("segments").EnumerateArray()) {
            string file=item.GetProperty("file").GetString()!, audio=item.GetProperty("audio").GetString()!;
            if(!File.Exists(file)||!File.Exists(audio)) throw new FileNotFoundException("验收源文件或配音缺失。");
            await using var stream=File.OpenRead(file); string sha=Convert.ToHexString(await SHA256.HashDataAsync(stream)).ToLowerInvariant();
            if(sha!=item.GetProperty("sha256").GetString()!.ToLowerInvariant()) throw new InvalidOperationException("源镜SHA不匹配。");
            double fps=item.GetProperty("fps").GetDouble(); int start=item.GetProperty("start_frame").GetInt32(), end=item.GetProperty("end_frame").GetInt32();
            var video=new Video { Name=Path.GetFileName(file), LocalPath=file, ContentHash=sha, Fps=fps, Width=item.GetProperty("width").GetInt32(), Height=item.GetProperty("height").GetInt32(), Duration=item.GetProperty("source_duration").GetDouble() };
            var seg=new Segment { Video=video, SegmentIndex=$"seg_{index+1:D3}", Fps=fps, StartFrame=start,EndFrame=end,StartTime=start/fps,EndTime=end/fps,VisualDescription=item.GetProperty("reference").GetString() };
            var dub=new SegmentDub { Segment=seg, AudioFilePath=audio, AudioDuration=item.GetProperty("audio_duration").GetDouble(), VoiceId="原稿已合成", StatusRaw="Completed" };
            dub.CaptionLines=item.GetProperty("captions").EnumerateArray().Select(c=>new CaptionLine(c.GetProperty("text").GetString()!,c.GetProperty("start").GetDouble(),c.GetProperty("end").GetDouble())).ToList();
            var ss=new SchemeSegment { Scheme=scheme,Segment=seg,Position=++index,SelectedSegmentDubId=dub.Id };
            db.AddRange(video,seg,dub,ss,new ProjectVideo { Project=project,Video=video });
        }
        if(index==0) throw new InvalidOperationException("没有可导入的真实分镜。");
        db.AddRange(project,scheme); await db.SaveChangesAsync(); result=new { projectId=project.Id,schemeId=scheme.Id,segments=index };
    } else if (action == "project-schemes" || action == "project-timeline" || action == "project-export") {
        var readOnly = new Microsoft.Data.Sqlite.SqliteConnectionStringBuilder { DataSource=dbPath, Mode=Microsoft.Data.Sqlite.SqliteOpenMode.ReadOnly }.ToString();
        var projectOptions = new DbContextOptionsBuilder<MixCutDbContext>().UseSqlite(readOnly).Options;
        await using var projectDb = new MixCutDbContext(projectOptions);
        if (action == "project-schemes") {
            result = await projectDb.Schemes.AsNoTracking().Select(x=>new { x.Id,x.Name,x.ProjectId,x.StrategyId,Segments=x.SchemeSegments.Count }).ToListAsync();
        } else {
            var id=Guid.Parse(Get("id"));
            var scheme=await projectDb.Schemes.Include(x=>x.SchemeSegments).ThenInclude(x=>x.Segment!).ThenInclude(x=>x.SegmentDubs).AsSplitQuery().SingleAsync(x=>x.Id==id);
            await projectDb.Videos.LoadAsync();
            var config=new ExportConfig();
            if (!string.IsNullOrWhiteSpace(Get("bgm"))) { config.BgmPath=Get("bgm"); config.BgmVolume=p.TryGetProperty("volume",out var vol)?vol.GetDouble():0.6; }
            string mode=Get("mode");
            if (action == "project-export") {
                string output=Path.GetFullPath(Get("output"));
                if (!p.TryGetProperty("database",out _) || !Path.GetFileName(dbPath).Equals("mixcut-02-real-isolated.db",StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("验收导出必须使用明确指定的隔离数据库。");
                if (!string.Equals(Path.GetDirectoryName(output),Path.GetDirectoryName(Path.GetFullPath(dbPath)),StringComparison.OrdinalIgnoreCase) || Path.GetExtension(output)!=".mp4") throw new InvalidOperationException("验收输出必须位于隔离项目目录。");
                var audioService = new DubExportService(new FFmpegRunner(NullLogger<FFmpegRunner>.Instance),NullLogger<DubExportService>.Instance,new AppSettings());
                if (mode=="dub") {
                    var input=DubExportInput.From(scheme) ?? throw new InvalidOperationException("方案没有有效分镜。");
                    if (Flag("compat")) {
                        string music=Get("compat_music"); if (!File.Exists(music) || input.Segments.Count<2) throw new InvalidOperationException("兼容性测试缺少音乐或分镜。");
                        var parts=input.Segments.ToList(); parts[1]=parts[1] with { HasHardSubtitle=true, MaskStyleRaw="Solid", MaskRect=new SubtitleMaskRect(0,.78,1,.1), FreezePadFrames=1, BgmAudioPath=music };
                        input=new DubExportInput(parts,input.MaxWidth,input.MaxHeight);
                    }
                    await FactorySiteExport.ExportAsync(input,scheme.Name,output,config,audioService,_=>{},default);
                } else {
                    var input=ExportInput.FromScheme(scheme) ?? throw new InvalidOperationException("方案没有有效分镜。");
                    await FactorySiteExport.ExportAsync(input,scheme.Name,output,config,audioService,_=>{},default);
                }
                result=new {output};
            } else if (mode=="dub") {
                var input=DubExportInput.From(scheme) ?? throw new InvalidOperationException("方案没有有效分镜。");
                result=await FactoryTimelineBuilder.FromAsync(input,config);
            } else {
                var input=ExportInput.FromScheme(scheme) ?? throw new InvalidOperationException("方案没有有效分镜。");
                result=await FactoryTimelineBuilder.FromAsync(input,config);
            }
        }
    } else if (action == "migrate") {
        await using var db=await factory.CreateDbContextAsync(); await db.Database.MigrateAsync(); result=new { migrated=true };
    } else if (action == "policy-show" || action == "policy-set") {
        await using var db=await factory.CreateDbContextAsync(); var prefs=await db.Preferences.AsNoTracking().SingleAsync();
        if (action == "policy-set") {
            int? daily=p.TryGetProperty("daily_limit",out var dl) ? (dl.ValueKind == JsonValueKind.Null || dl.GetInt32()==0 ? null : dl.GetInt32()) : prefs.DailyLimit;
            int gap=p.TryGetProperty("gap",out var gp)?gp.GetInt32():prefs.GapMinutes;
            int count=p.TryGetProperty("accounts",out var ac)?ac.GetInt32():prefs.AccountsPerPlatform;
            bool aiD=p.TryGetProperty("ai_douyin",out var ad)?ad.GetBoolean():prefs.DeclareAiDouyin;
            bool aiX=p.TryGetProperty("ai_xiaohongshu",out var ax)?ax.GetBoolean():prefs.DeclareAiXiaohongshu;
            bool aiC=p.TryGetProperty("ai_channels",out var av)?av.GetBoolean():prefs.DeclareAiChannels;
            await queue.SavePolicyAsync(daily,gap,Get("windows",prefs.Windows),count,aiD,aiX,aiC,DateTime.Now);
            if (p.TryGetProperty("douyin_gap_minutes",out var dg) || p.TryGetProperty("login_check_hours",out _))
                await new AccountService(factory,new SidecarService()).SetCadenceAsync(dg.ValueKind == JsonValueKind.Undefined ? prefs.DouyinGapMinutes : dg.GetInt32(),
                    p.TryGetProperty("login_check_hours",out var lh) ? lh.GetInt32() : prefs.LoginCheckHours);
            await using var refreshed=await factory.CreateDbContextAsync(); prefs=await refreshed.Preferences.AsNoTracking().SingleAsync();
        }
        result=new { prefs.DailyLimit,prefs.GapMinutes,prefs.DouyinGapMinutes,prefs.LoginCheckHours,prefs.Windows,prefs.AccountsPerPlatform,prefs.DeclareAiDouyin,prefs.DeclareAiXiaohongshu,prefs.DeclareAiChannels };
    } else if (action == "account-policy") {
        var id=Guid.Parse(Get("id")); await using var db=await factory.CreateDbContextAsync();
        var account=await db.Accounts.AsNoTracking().SingleAsync(a=>a.Id==id);
        if (p.TryGetProperty("content_types",out var types)) account.ContentTypes=types.GetString()!;
        if (p.TryGetProperty("factory_ratio",out var fr)) account.FactoryRatio=fr.GetInt32();
        if (p.TryGetProperty("article_ratio",out var ar)) account.ArticleRatio=ar.GetInt32();
        if (p.TryGetProperty("daily_limit",out var dl)) account.DailyLimitOverride=dl.ValueKind==JsonValueKind.Null?null:dl.GetInt32();
        if (p.TryGetProperty("gap",out var gap)) account.GapMinutesOverride=gap.ValueKind==JsonValueKind.Null?null:gap.GetInt32();
        if (p.TryGetProperty("windows",out var win)) account.WindowsOverride=win.ValueKind==JsonValueKind.Null?null:win.GetString();
        await new AccountService(factory,new SidecarService()).SaveAsync(account,true); result=account;
    } else if (action == "account-unpause") {
        var id=Guid.Parse(Get("id")); var service=new AccountService(factory,new SidecarService());
        var account=(await service.ListAsync()).Single(a=>a.Id==id); account.Paused=false;
        await service.SaveAsync(account,true); result=new {account.Id,paused=false,consecutiveFailures=0};
    } else if (action == "accounts-policy-bulk") {
        var ids=p.GetProperty("ids").EnumerateArray().Select(v=>Guid.Parse(v.GetString()!)).ToArray();
        await new AccountService(factory,new SidecarService()).SetContentTypesAsync(ids,Get("content_types"));
        result=new {updated=ids.Length};
    } else if (action == "inbox-configure") {
        var inbox = new PublishInbox(factory,queue); await inbox.ConfigureExtraAsync(Get("path"),Get("platform"),Guid.Parse(Get("account")),Flag("test")); result=new { configured=true };
    } else if (action == "inbox-record-origins") {
        var inbox=new PublishInbox(factory,queue); var ids=p.GetProperty("ids").EnumerateArray().Select(v=>Guid.Parse(v.GetString()!)); await inbox.RecordExtraOriginsAsync(ids); result=new { recorded=true };
    } else if (action == "inbox-status") {
        await using var db=await factory.CreateDbContextAsync(); var prefs=await db.Preferences.AsNoTracking().SingleAsync(); result=new { prefs.ExtraInboxPath,prefs.ExtraInboxPlatform,prefs.ExtraInboxAccountId,prefs.ExtraInboxIsTest,prefs.AutoImportPlatforms,prefs.AutoPublishEnabled,prefs.AutoImportEnabled,prefs.InboxInitialized,excludedPaths=await db.InboxBaseline.CountAsync(b=>b.VideoSha256=="*") };
    } else if (action == "inbox-baseline") {
        var inbox = new PublishInbox(factory,queue);
        var manifest = Path.GetFullPath(Get("manifest"));
        var workspace = Directory.GetParent(Path.GetDirectoryName(manifest)!)!.FullName;
        result = new { excludedPaths = await inbox.ExcludeListedPathsAsync(manifest,workspace,Flag("retire_extra_tests")) };
    } else if (action == "inbox-matrix-scan") {
        var inbox = new PublishInbox(factory,queue);
        int rounds = p.TryGetProperty("rounds", out var count) ? count.GetInt32() : 1;
        if (rounds < 1 || rounds > 100) throw new ArgumentException("扫描轮数需为 1 到 100。");
        var snapshots = new List<object>();
        for (int i=0; i<rounds; i++) {
            await inbox.ScanAsync(DateTime.Now, default);
            var tasks = await queue.ListAsync(); snapshots.Add(new { round=i+1, inbox.Status, drafts=tasks.Count(t=>t.Status=="draft"), confirmed=tasks.Count(t=>t.Status=="confirmed"), published=tasks.Count(t=>t.Status=="published"), total=tasks.Count });
            if (i+1<rounds) await Task.Delay(TimeSpan.FromSeconds(2));
        }
        result=snapshots;
    } else if (action == "inbox-scan") {
        var inbox = new PublishInbox(factory,queue); await inbox.ScanExtraAsync(); await Task.Delay(TimeSpan.FromSeconds(2)); result = new { added=await inbox.ScanExtraAsync() };
    } else if (action == "inbox-watch") {
        using var mutex = new System.Threading.Mutex(true, "Local\\MixCutCliInboxWatcher", out bool acquired);
        if (!acquired) throw new InvalidOperationException("Inbox watcher already running");
        var inbox = new PublishInbox(factory,queue);
        while(true) { try { await inbox.ScanExtraAsync(); } catch(Exception error) { Console.Error.WriteLine(DateTime.Now.ToString("O") + " " + error.Message); } await Task.Delay(TimeSpan.FromSeconds(20)); }
    } else if (action == "matrix-automation") {
        if (p.TryGetProperty("platforms", out var selectedPlatforms)) {
            var inbox = new PublishInbox(factory,queue);
            await inbox.SetPlatformsAsync(selectedPlatforms.EnumerateArray().Select(x=>x.GetString()!));
        }
        if (p.TryGetProperty("enabled", out var enabled)) await queue.SetAutoPublishAsync(enabled.GetBoolean());
        await using var db=await factory.CreateDbContextAsync();
        var prefs=await db.Preferences.AsNoTracking().SingleAsync(); result=new { prefs.AutoPublishEnabled,prefs.AutoImportEnabled,prefs.AutoImportPlatforms };
    } else if (action == "queue-progress") {
        var id=Guid.Parse(Get("task")); var path=Path.Combine(AppPaths.LogDirectory,"发布",$"{id:N}-progress.jsonl");
        if (!File.Exists(path)) result=new {task=id,available=false};
        else { var line=(await File.ReadAllLinesAsync(path)).LastOrDefault();
            if (string.IsNullOrEmpty(line)) result=new {task=id,available=false};
            else { var ev=JsonDocument.Parse(line).RootElement.Clone(); var at=ev.GetProperty("at").GetDateTimeOffset();
                result=new {task=id,available=true,secondsSinceLastEvent=Math.Max(0,(DateTimeOffset.UtcNow-at).TotalSeconds),lastEvent=ev}; } }
    } else if (action == "queue-prepare-only") {
        var sidecar=new SidecarService(); var runner=new PublishRunner(factory,new AccountService(factory,sidecar),sidecar,TimeProvider.System);
        runner.Progress += line => Console.Error.WriteLine(line);
        var reply=await runner.PrepareOnlyAsync(Guid.Parse(Get("task")),Guid.Parse(Get("account")),Get("sha"),CancellationToken.None);
        result=new {reply.Ok,reply.Data,reply.Error};
    } else if (action == "queue-run-next") {
        var sidecar=new SidecarService();
        var runner=new PublishRunner(factory,new AccountService(factory,sidecar),sidecar,TimeProvider.System);
        runner.Progress += line => Console.Error.WriteLine(line);
        result = new { processed=await runner.RunOneAsync(CancellationToken.None) };
    } else if (action == "account-check" || action == "account-find-title") {
        var id=Guid.Parse(Get("id")); await using var db=await factory.CreateDbContextAsync();
        var account=await db.Accounts.AsNoTracking().SingleAsync(a=>a.Id==id);
        if(await db.Tasks.AnyAsync(t=>t.Status=="publishing")) throw new InvalidOperationException("已有发布操作，暂不检查会话");
        var sidecar=new SidecarService();
        var command=new List<string>{"check","--platform",account.Platform,"--account",id.ToString("N")};
        PublishTask? task=null;
        string expectedWork=Get("post_id");
        if(action=="account-find-title") {
            var taskId=Guid.Parse(Get("task"));
            task=await db.Tasks.AsNoTracking().SingleAsync(t=>t.Id==taskId);
            if(task.AccountId!=id || task.Platform!=account.Platform || !task.VideoSha256.Equals(Get("sha"),StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("待查任务、平台、账号或 SHA 不符");
            if (!string.IsNullOrWhiteSpace(account.PlatformUserId)) command.AddRange(["--expected-user-id", account.PlatformUserId]);
            if (Flag("reconcile") && (account.Platform is "douyin" or "xiaohongshu") && string.IsNullOrWhiteSpace(account.PlatformUserId))
                throw new InvalidOperationException("账号身份未核验，不能签收作品");
            command.AddRange(["--find-title",task.Title,"--find-description",task.Description]);
            if (task.StartedAt is DateTime started)
                command.AddRange(["--posted-after",new DateTimeOffset(DateTime.SpecifyKind(started,DateTimeKind.Local)).ToUnixTimeSeconds().ToString()]);
            if (expectedWork.Length > 0) command.AddRange(["--expect-work-id",expectedWork]);
            command.AddRange(["--screenshot",Path.Combine(Path.GetTempPath(),$"mixcut-{account.Platform}-{id:N}-manage.png")]);
        }
        var reply=action=="account-check"
            ? await new AccountService(factory,sidecar).AuthenticateAsync(id,false,CancellationToken.None)
            : await sidecar.ExecuteAsync(command,TimeSpan.FromSeconds(90),null,CancellationToken.None);
        JsonElement? receipt=null;
        if(reply.Data.ValueKind==JsonValueKind.Object && reply.Data.TryGetProperty("receipt",out var foundReceipt)) receipt=foundReceipt;
        bool reconciled=false;
        if(task != null && Flag("reconcile"))
        {
            if (!reply.Ok || reply.LoggedIn != true || receipt is not { } confirmed ||
                reply.Text("platform_user_id") != account.PlatformUserId)
                throw new InvalidOperationException("尚未从已验证账号读到作品回执");
            if (expectedWork.Length > 0 && (!confirmed.TryGetProperty("work_id",out var work) ||
                work.ValueKind != JsonValueKind.String || work.GetString() != expectedWork))
                throw new InvalidOperationException("实际作品编号与指定编号不符，未签收");
            var verified = JsonNode.Parse(confirmed.GetRawText())!.AsObject();
            verified["platform_user_id"] = account.PlatformUserId;
            await queue.ReconcilePublishedAsync(task.Id,id,task.VideoSha256,JsonSerializer.SerializeToElement(verified));
            reconciled=true;
        }
        result=new {account.Id,account.Name,account.Platform,reply.Ok,reply.LoggedIn,reply.Error,receipt,reconciled};
    } else if (action == "account-audit") {
        var id=Guid.Parse(Get("id")); await using var db=await factory.CreateDbContextAsync();
        var account=await db.Accounts.AsNoTracking().SingleAsync(a=>a.Id==id);
        var today=DateTime.Today; var tomorrow=today.AddDays(1);
        var tasks=await db.Tasks.AsNoTracking().Where(t=>t.AccountId==id).ToListAsync();
        var sent=tasks.Where(t=>t.Status=="published" && t.PublishedAt>=today && t.PublishedAt<tomorrow).ToList();
        result=new {account.Id,account.Name,account.Platform,account.Paused,account.LoginStatus,account.LastCheckedAt,account.LastLoginAt,
            account.DailyLimit,normalPublishedToday=sent.Count(t=>!t.IsTest),testPublishedToday=sent.Count(t=>t.IsTest),
            confirmed=tasks.Count(t=>t.Status=="confirmed"),publishing=tasks.Count(t=>t.Status=="publishing")};
    } else if (action == "list" || action == "inspect") {
        var tasks = await queue.ListAsync();
        if(action == "inspect") { var id=Guid.Parse(Get("id")); var task=tasks.SingleOrDefault(x=>x.Id==id) ?? throw new ArgumentException("task not found"); result=task; }
        else result=tasks;
    } else if (action == "withdraw-tasks") {
        var ids = p.GetProperty("ids").EnumerateArray().Select(v => Guid.Parse(v.GetString()!)).ToArray();
        await queue.WithdrawAsync(ids);
        result = new { withdrawn = ids.Length };
    } else if (action == "delete-drafts") {
        var expected=p.GetProperty("items").EnumerateArray().ToDictionary(x=>Guid.Parse(x.GetProperty("id").GetString()!),x=>x.GetProperty("sha256").GetString()!);
        await queue.DeleteDraftsAsync(expected); result=new {deleted=expected.Count};
    } else if (action == "plan") {
        var ids=p.GetProperty("ids").EnumerateArray().Select(v=>Guid.Parse(v.GetString()!)).ToArray();
        result=await queue.PlanAsync(ids,DateTime.Parse(Get("first")),DateTime.Parse(Get("last")),Get("windows"),p.GetProperty("gap").GetInt32(),DateTime.Now,false);
    } else if (action == "preview") {
        var ids = p.GetProperty("ids").EnumerateArray().Select(v=>Guid.Parse(v.GetString()!)).ToHashSet();
        await using var db=await factory.CreateDbContextAsync(); var all=await db.Tasks.AsNoTracking().ToListAsync(); var drafts=all.Where(t=>ids.Contains(t.Id) && t.Status=="draft").ToList();
        if(drafts.Count!=ids.Count || ids.Count==0) throw new ArgumentException("selected tasks must be existing drafts");
        var accounts=await db.Accounts.AsNoTracking().ToListAsync(); var preferences=await db.Preferences.AsNoTracking().SingleAsync();
        var first=DateTime.Parse(Get("first")); var last=DateTime.Parse(Get("last")); var scheduleOptions=ScheduleOptions.Parse(Get("windows",preferences.Windows),p.TryGetProperty("gap",out var gap)?gap.GetInt32():preferences.GapMinutes,preferences.DailyLimit,preferences.DouyinGapMinutes);
        result=PublishScheduler.Plan(drafts,accounts,all,first,last,DateTime.Now,scheduleOptions);
    } else if (action == "import") {
        var media=PublishSources.FromPath(Get("path"),Get("batch"));
        if(media.Count==0) throw new ArgumentException("no MP4 media found");
        var imported=await queue.ImportAsync(media,[Get("platform")],Get("title","{标题}"),Get("description"),Get("tags"),isTest:Flag("test"));
        result=new {imported.Added,imported.Skipped};
    } else if (action == "retry-failed") {
        var id=Guid.Parse(Get("id")); var task=(await queue.ListAsync()).SingleOrDefault(t=>t.Id==id) ?? throw new ArgumentException("task not found");
        if (task.Status != "failed" || task.VideoSha256 != Get("sha") || task.Platform != Get("platform") || task.AccountId != Guid.Parse(Get("account")))
            throw new ArgumentException("失败任务、账号、平台或 SHA 不符");
        await queue.RetryAndConfirmAsync(id,DateTime.Now); result=(await queue.ListAsync()).Single(t=>t.Id==id);
    } else if (action == "schedule" || action == "confirm") {
        var id=Guid.Parse(Get("id"));var task=(await queue.ListAsync()).SingleOrDefault(t=>t.Id==id) ?? throw new ArgumentException("task not found");
        var expected=Get("sha");if(expected.Length!=64 || !task.VideoSha256.Equals(expected,StringComparison.OrdinalIgnoreCase) || task.Platform!=Get("platform")) throw new ArgumentException("task SHA256 or platform mismatch");
        if(action=="schedule") {
            var account=Guid.Parse(Get("account")); var at=DateTime.Parse(Get("at"));
            await queue.EditAsync(id,account,at,task.Title,Get("description",task.Description),Get("tags",task.Tags),DateTime.Now,directConnection:Flag("direct"),isTest:Flag("test"),requirePublic:Flag("public"));
        } else {
            if(task.AccountId != Guid.Parse(Get("account")) || task.Status!="draft") throw new ArgumentException("task is not the intended account draft");
            await queue.ConfirmAsync([id],DateTime.Now);
        }
        result=(await queue.ListAsync()).Single(t=>t.Id==id);
    } else throw new ArgumentException("unknown action");
    Console.WriteLine(JsonSerializer.Serialize(new { ok=true, result }));
} catch(Exception ex) { Console.WriteLine(JsonSerializer.Serialize(new {ok=false,error=ex.GetBaseException().Message})); Environment.ExitCode=1; }

sealed class Factory(DbContextOptions<PublishingDb> options) : IDbContextFactory<PublishingDb> {
    public PublishingDb CreateDbContext()=>new(options);
    public Task<PublishingDb> CreateDbContextAsync(CancellationToken token=default)=>Task.FromResult(CreateDbContext());
}
