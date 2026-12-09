using System.IO;
using System.Text.Json.Nodes;
using Microsoft.Extensions.Hosting;
using MixCut.Services.Publishing;
using MixCut.Utilities;
using Serilog;

namespace MixCut.Services.Content;

/// <summary>One desktop leader resumes the durable approved-script queue.</summary>
internal sealed class ScriptPipelineWorker(ContentBridge bridge, PublishQueue publishing) : BackgroundService
{
    private readonly TaskCompletionSource ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public void StartAfterMigration() => ready.TrySetResult();

    protected override async Task ExecuteAsync(CancellationToken token)
    {
        await ready.Task.WaitAsync(token);
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(20));
        var nextMediaScan = DateTimeOffset.MinValue;
        var nextWritingRetry = DateTimeOffset.MinValue;
        do
        {
            try
            {
                using var leader = File.Open(Path.Combine(AppPaths.Root, "script-pipeline-worker.lock"),
                    FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                if (DateTimeOffset.UtcNow >= nextWritingRetry)
                {
                    nextWritingRetry = DateTimeOffset.UtcNow.AddMinutes(1);
                    var writing = await bridge.RunAsync(new JsonObject { ["action"] = "v2-writing-resume" }, _ => { }, token);
                    if (writing["job_id"] is { } job && writing["status"]?.ToString() is "finished" or "failed")
                        Log.Information("写作任务 {WritingJob} {WritingStatus}: {WritingMessage}", job.ToString(),
                            writing["status"]?.ToString(), writing["message"]?.ToString());
                }
                var state = await bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-status" }, _ => { }, token);
                if (state["retractions"] is JsonArray retractions)
                {
                    foreach (var item in retractions.OfType<JsonObject>())
                    {
                        var batch = item["batch_id"]?.ToString();
                        var task = item["task_id"]?.ToString();
                        if (string.IsNullOrEmpty(batch) || string.IsNullOrEmpty(task)) continue;
                        if (!AppSettings.IsColleague) await publishing.RetractBatchAsync(batch, token);
                        await bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-retracted", ["task_id"] = task }, _ => { }, token);
                    }
                }
                var tasks = state["tasks"] as JsonArray;
                if (state["enabled"]?.GetValue<bool>() == true || tasks?.OfType<JsonObject>().Any(task =>
                        task["material_waiting"]?.GetValue<int>() == 1 && task["material_review"]?.GetValue<int>() == 1) == true)
                    await bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-step" }, _ => { }, token);
                if (DateTimeOffset.UtcNow >= nextMediaScan)
                {
                    nextMediaScan = DateTimeOffset.UtcNow.AddMinutes(2);
                    await bridge.RunAsync(new JsonObject { ["action"] = "v2-owned-discover" }, _ => { }, token);
                    if (!AppSettings.IsColleague)
                        await bridge.RunAsync(new JsonObject { ["action"] = "v2-material-resume" }, _ => { }, token);
                }
            }
            catch (IOException) { /* another desktop process owns the lease */ }
            catch (Exception ex) when (!token.IsCancellationRequested)
            { Log.Warning(ex, "Automatic script pipeline iteration failed"); }
        } while (await timer.WaitForNextTickAsync(token));
    }
}
