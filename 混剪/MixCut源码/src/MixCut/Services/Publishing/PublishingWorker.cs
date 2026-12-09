using System.IO;
using Microsoft.Extensions.Hosting;
using MixCut.Utilities;
using MixCut.Views.Components;
using Serilog;

namespace MixCut.Services.Publishing;

public sealed class PublishingWorker(AccountService accounts, PublishRunner runner, PublishInbox inbox, PublishQueue queue) : BackgroundService
{
    private readonly TaskCompletionSource _ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public void StartAfterMigration() => _ready.TrySetResult();
    public event Action? Changed;
    public bool IsLeader { get; private set; }
    public event Action<string>? Notice;
    internal void NotifyChanged() => Changed?.Invoke();

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        await _ready.Task.WaitAsync(stoppingToken);
        if (AppSettings.IsColleague) return;
        using var retry = new PeriodicTimer(TimeSpan.FromSeconds(20));
        do
        {
            FileStream lease;
            try { lease = File.Open(Path.Combine(AppPaths.Root, "publishing-worker.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
            catch (IOException) { continue; }
            using (lease)
            {
                runner.Changed += NotifyChanged;
                runner.Notice += Report;
                accounts.Notice += Report;
                try
                {
                    await runner.RecoverAsync(stoppingToken);
                    IsLeader = true; NotifyChanged();
                    await Task.WhenAll(DailyLoop(stoppingToken), RunLoop(stoppingToken), PendingReceiptLoop(stoppingToken), InboxLoop(stoppingToken));
                }
                catch (Exception ex) when (!stoppingToken.IsCancellationRequested)
                { Log.Warning(ex, "Cannot initialize the publishing runner"); Report("发布执行器暂未就绪，将重新检查任务状态。"); }
                finally { runner.Changed -= NotifyChanged; runner.Notice -= Report; accounts.Notice -= Report; IsLeader = false; }
            }
        } while (await retry.WaitForNextTickAsync(stoppingToken));
    }

    private void Report(string message)
    {
        Notice?.Invoke(message);
        ToastService.Show(message);
    }

    private async Task RunLoop(CancellationToken token)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(20));
        do
        {
            if (AppSettings.IsColleague) return;
            try { if (await runner.RunOneAsync(token)) await queue.ReplanAutoAsync(DateTime.Now, token); }
            catch (Exception ex) when (!token.IsCancellationRequested)
            { Log.Warning(ex, "Publishing runner iteration failed"); Report("发布执行器遇到错误，请查看任务状态与日志。"); }
        } while (await timer.WaitForNextTickAsync(token));
    }

    private async Task PendingReceiptLoop(CancellationToken token)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(20));
        do
        {
            if (AppSettings.IsColleague) return;
            try { await runner.PollPendingAsync(token); }
            catch (Exception ex) when (!token.IsCancellationRequested)
            { Log.Warning(ex, "Pending publication receipt check failed"); }
        } while (await timer.WaitForNextTickAsync(token));
    }

    private async Task InboxLoop(CancellationToken token)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(20));
        do
        {
            if (AppSettings.IsColleague) return;
            try
            {
                if (await inbox.ScanAsync(DateTime.Now, token)) NotifyChanged();
                await PublishDashboard.WriteAsync(await queue.ListAsync(), token);
            }
            catch (Exception ex) when (!token.IsCancellationRequested)
            {
                Log.Warning(ex, "Cannot scan finished video folders");
                if (inbox.ScanFailed(ex.GetBaseException().Message)) NotifyChanged();
            }
        } while (await timer.WaitForNextTickAsync(token));
    }

    private async Task DailyLoop(CancellationToken token)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromMinutes(1));
        do
        {
            if (AppSettings.IsColleague) return;
            try
            {
                var issues = await accounts.DailyCheckAsync(DateTime.Now, token);
                if (issues != null)
                {
                    if (issues.Count > 0) Report("每日登录检查：" + string.Join("、", issues.Take(4)));
                    await queue.ReplanAutoAsync(DateTime.Now, token);
                    NotifyChanged();
                }
            }
            catch (Exception ex) when (!token.IsCancellationRequested) { Log.Warning(ex, "Daily publishing account check failed"); }
        } while (await timer.WaitForNextTickAsync(token));
    }
}
