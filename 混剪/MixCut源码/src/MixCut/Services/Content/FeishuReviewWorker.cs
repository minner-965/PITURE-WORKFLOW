using System.IO;
using System.Text.Json.Nodes;
using Microsoft.Extensions.Hosting;
using MixCut.Utilities;
using Serilog;

namespace MixCut.Services.Content;

/// <summary>独立于自动制片开关和写稿队列的飞书审核同步。</summary>
internal sealed class FeishuReviewWorker(AppSettings settings) : BackgroundService
{
    public event Action<string>? Notice;
    private readonly FeishuNoticeTracker _notices=FeishuNoticeTracker.Load(Path.Combine(AppPaths.Root,"feishu-notice-state.json"));
    private readonly TaskCompletionSource _ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    internal void StartAfterMigration() => _ready.TrySetResult();
    protected override async Task ExecuteAsync(CancellationToken token)
    {
        await _ready.Task.WaitAsync(token);
        using var timer = new PeriodicTimer(TimeSpan.FromMinutes(1));
        do
        {
            try
            {
                using var leader = File.Open(Path.Combine(AppPaths.Root,"feishu-review-worker.lock"),
                    FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                var config=await FeishuNativeBridge.RunAsync(settings,new JsonObject { ["action"]="v2-feishu-settings" },token);
                if (config["settings"]?["enabled"]?.GetValue<bool>() == true)
                {
                    JsonObject state;bool localFailure=false;
                    try { state=await FeishuNativeBridge.RunAsync(settings,new JsonObject { ["action"]="v2-feishu-sync" },token); }
                    catch (Exception ex) when (!token.IsCancellationRequested)
                    {
                        string? known=null;
                        try { known=settings.GetFeishuSecret(); } catch (Exception) { }
                        Log.Warning("飞书调用异常 {Type}: {Diagnostic}",ex.GetType().Name,FeishuNativeBridge.RedactDiagnostic(ex.Message,known));
                        localFailure=true;
                        try { state=await FeishuNativeBridge.RunAsync(settings,new JsonObject { ["action"]="v2-feishu-status" },token); }
                        catch (Exception) when (!token.IsCancellationRequested) { state=new JsonObject(); }
                    }
                    var notices=(state["notices"] as JsonArray)?.DeepClone().AsArray() ?? new JsonArray();
                    if (localFailure && notices.Count==0)
                        notices.Add(new JsonObject { ["kind"]="local",["at"]="active",["message"]="飞书审核同步未完成，请检查密钥或网络。" });
                    string? configuredSecret=null;
                    try { configuredSecret=settings.GetFeishuSecret(); } catch (Exception) { /* message still receives pattern redaction */ }
                    foreach (var item in notices.OfType<JsonObject>())
                        if (item["message"] is { } value) item["message"]=FeishuNativeBridge.RedactDiagnostic(value.ToString(),configuredSecret);
                    var messages=_notices.Observe(notices);
                    var recovered=!localFailure && state["ok"]?.GetValue<bool>()==true && _notices.Clear("local");
                    if (messages.Count>0 || recovered) _notices.Save(Path.Combine(AppPaths.Root,"feishu-notice-state.json"));
                    foreach (var message in messages)
                    {
                        Log.Warning("飞书审核同步：{Diagnostic}",message);
                        Notice?.Invoke(message);
                    }
                }
            }
            catch (IOException) { /* another desktop process owns the lease */ }
            catch (Exception ex) when (!token.IsCancellationRequested)
            { Log.Warning("飞书审核同步未完成：{Type}",ex.GetType().Name); }
        } while (await timer.WaitForNextTickAsync(token));
    }
}
