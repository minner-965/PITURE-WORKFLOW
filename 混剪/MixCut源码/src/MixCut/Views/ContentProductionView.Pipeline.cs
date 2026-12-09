using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using MixCut.Services.Publishing;
using MixCut.Utilities;

namespace MixCut.Views;

public partial class ContentProductionView
{
    private readonly PublishQueue? _publishQueue;
    private bool _readingPipeline;
    private bool _changingPipeline;
    private sealed record PipelineItem(string Title, string Detail, JsonObject? Script = null,
        PublishTask? Publication = null, JsonObject? Review = null);

    private void ConfigurePipeline()
    {
        var timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(15) };
        timer.Tick += async (_, _) => await RefreshPipelineAsync();
        Loaded += async (_, _) => { timer.Start(); await RefreshPipelineAsync(); };
        Unloaded += (_, _) => timer.Stop();
    }

    private async Task RefreshPipelineAsync()
    {
        if (_publishQueue == null || _readingPipeline || _changingPipeline || !IsVisible) return;
        _readingPipeline = true;
        try
        {
            var result = await _bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-status" }, _ => { }, CancellationToken.None);
            var publications = AppSettings.IsColleague ? [] : await _publishQueue.ListAsync();
            AutoProduce.IsChecked = result["enabled"]?.GetValue<bool>() == true;
            AutoPublish.IsChecked = !AppSettings.IsColleague && await _publishQueue.GetAutoPublishAsync();
            FactoryStages.Children.Clear();
            ScienceStages.Children.Clear();
            var reviewed = Objects(result["pending_items"]).Select(r => new PipelineItem(S(r, "title"), "", Review: r)).ToList();
            AddStage(FactoryStages, "待审", reviewed);
            var jobs = Objects(result["tasks"]).ToList();
            foreach (var label in new[] { "排队", "制作中", "配音", "选镜", "补素材", "出片", "质检", "已送收件", "待处理" })
            {
                var items = jobs.Where(j => (S(j, "status_label") is { Length: > 0 } current ? current : S(j, "status")) == label)
                    .Select(j => new PipelineItem(S(j, "title"), string.Join("\n",
                        new[] { S(j, "reason"), Joined(j["log_tail"]) }.Where(s => s.Length > 0)), Script: j)).ToList();
                if (label == "待处理")
                {
                    items.AddRange(PublicationItems(publications, "factory", "failed", "verification_pending"));
                    items.AddRange(Objects(result["feishu_abandonment_attention"])
                        .Select(row => new PipelineItem(S(row,"title"), S(row,"reason"))));
                }
                AddStage(FactoryStages, label, items);
            }
            AddStage(ScienceStages, "新片", PublicationItems(publications, "article", "draft"));
            foreach (var (panel, kind) in new[] { (FactoryStages, "factory"), (ScienceStages, "article") })
            {
                AddStage(panel, "已排期", PublicationItems(publications, kind, "confirmed", "publishing"));
                AddStage(panel, "已发布", PublicationItems(publications, kind, "published"));
            }
            AddStage(ScienceStages, "待处理", PublicationItems(publications, "article", "failed", "verification_pending"));
            var queued = publications.Where(p => p.AutoImported && p.Status is "draft" or "confirmed" or "publishing").ToList();
            var last = queued.Max(p => p.ScheduledAt);
            var estimate = queued.Count == 0 ? "" : last.HasValue && queued.All(p => p.ScheduledAt.HasValue)
                ? $" · 预计 {Math.Max(1, (last.Value.Date - DateTime.Today).Days + 1)} 天发完" : " · 含待分配任务";
            PipelineSummary.Text = $"发布队列 {queued.Count} 条{estimate}";
        }
        catch (Exception ex) { PipelineSummary.Text = ex.GetBaseException().Message; }
        finally { _readingPipeline = false; }
    }

    private static List<PipelineItem> PublicationItems(List<PublishTask> tasks, string kind, params string[] states) =>
        tasks.Where(t => t.ContentType == kind && states.Contains(t.Status))
            .Select(t => new PipelineItem(t.Title, string.Join("　", new[] { t.PlatformLabel, t.AccountName, t.StatusLabel,
                t.ScheduledAt?.ToString("MM-dd HH:mm"), t.Error, t.PlanNote, t.PostUrl }.Where(s => !string.IsNullOrWhiteSpace(s))), Publication: t)).ToList();

    private void AddStage(Panel panel, string label, List<PipelineItem> items)
    {
        var button = new Button { Content = $"{label} {items.Count}", Padding = new Thickness(6, 2, 6, 2), Margin = new Thickness(0,1,5,1) };
        button.Click += (_, _) => ShowStage(label, items);
        panel.Children.Add(button);
    }

    private void ShowStage(string label, List<PipelineItem> items)
    {
        var panel = new StackPanel { Margin = new Thickness(14) };
        var window = new Window { Title = $"{label} · {items.Count} 条", Width = 620, Height = 420,
            Owner = Window.GetWindow(this), WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto } };
        if (items.Count == 0) panel.Children.Add(new TextBlock { Text = "暂无任务" });
        foreach (var item in items)
        {
            panel.Children.Add(new TextBlock { Text = item.Title, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0,6,0,2), TextWrapping = TextWrapping.Wrap });
            if (item.Detail.Length > 0) panel.Children.Add(new TextBlock { Text = item.Detail, TextWrapping = TextWrapping.Wrap });
            if (item.Review is { } review)
            {
                AddAction("审阅这篇", () => { _v2Variant = S(review,"variant_id");
                    Run(() => new JsonObject { ["action"] = "list", ["id"] = S(review,"ref_id") }, _ => Tabs.SelectedItem = CreativeEditorTab);
                    return Task.CompletedTask; });
            }
            if (label == "排队" && item.Script is { } approved)
            {
                AddAction("制作此篇", async () =>
                {
                    var result = await _bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-step",
                        ["approved_task_id"] = S(approved, "task_id") }, message => Status.Text = message, CancellationToken.None);
                    Status.Text = S(result, "reason") is { Length: > 0 } reason ? reason : S(result, "message");
                });
            }
            if (label != "待处理") continue;
            if (item.Script is { } job)
            {
                AddAction("重试此篇", () => PipelineAction(job, "retry"));
                AddAction("放弃此篇", () => PipelineAction(job, "cancel"));
            }
            if (!AppSettings.IsColleague && item.Publication is { } publication && _publishQueue != null)
            {
                if (publication.Status == "failed") {
                    AddAction("重发此条", () => _publishQueue.RetryAndConfirmAsync(publication.Id, DateTime.Now));
                    AddAction("撤回", () => _publishQueue.WithdrawAsync([publication.Id]));
                }
            }
        }
        window.Show();
        void AddAction(string caption, Func<Task> action)
        {
            var button = new Button { Content = caption, HorizontalAlignment = HorizontalAlignment.Left };
            button.Click += async (_, _) => {
                button.IsEnabled = false;
                try { await action(); window.Close(); await RefreshPipelineAsync(); }
                catch (Exception ex) { Status.Text = ex.GetBaseException().Message; button.IsEnabled = true; }
            };
            panel.Children.Add(button);
        }
    }

    private Task<JsonObject> PipelineAction(JsonObject job, string operation) =>
        _bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-action", ["task_id"] = S(job, "task_id"), ["operation"] = operation }, _ => { }, CancellationToken.None);

    private async void PipelineToggleClick(object sender, RoutedEventArgs e) => await ChangePipelineAsync(sender == AutoProduce, sender == AutoPublish);
    private async void PipelinePauseClick(object sender, RoutedEventArgs e)
    {
        AutoProduce.IsChecked = false; AutoPublish.IsChecked = false;
        await ChangePipelineAsync(true, true);
    }
    private async Task ChangePipelineAsync(bool produce, bool publish)
    {
        if (_publishQueue == null || _changingPipeline) return;
        _changingPipeline = true;
        try
        {
            if (publish && !AppSettings.IsColleague) await _publishQueue.SetAutoPublishAsync(AutoPublish.IsChecked == true);
            if (produce) await _bridge.RunAsync(new JsonObject { ["action"] = "v2-pipeline-toggle", ["enabled"] = AutoProduce.IsChecked == true }, _ => { }, CancellationToken.None);
        }
        catch (Exception ex) { Status.Text = ex.GetBaseException().Message; }
        finally { _changingPipeline = false; await RefreshPipelineAsync(); }
    }
}
