using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using MixCut.Services.Publishing;
using MixCut.Views.Shared;

namespace MixCut.Views;

public partial class PublishingCenter
{
    private readonly AccountService _accounts;
    private readonly PublishingWorker _worker;
    private readonly PublishQueue _queue;
    private readonly PublishInbox _inbox;
    private List<PublishAccount> _accountRows = [];
    private List<PublishTask> _tasks = [];
    private bool _busy;
    private bool _loadPrefs = true;
    private long _revision;

    private async void BoardLoaded(object sender, RoutedEventArgs e)
    {
        _worker.Changed += OnBoardChanged;
        await GuardRefresh();
    }
    private void BoardUnloaded(object sender, RoutedEventArgs e) => _worker.Changed -= OnBoardChanged;
    private void OnBoardChanged() => Dispatcher.InvokeAsync(async () => await GuardRefresh());
    private async Task GuardRefresh()
    {
        try { await ReloadBoard(); } catch (Exception ex) { Feedback.Text = ex.GetBaseException().Message; }
    }
    private async Task ReloadBoard()
    {
        long rev = ++_revision;
        var accounts = await _accounts.ListAsync(); var tasks = await _queue.ListAsync();
        if (rev != _revision) return;
        _accountRows = accounts; _tasks = tasks;
        var prefs = await _accounts.GetPreferencesAsync();
        if (rev != _revision) return;
        AutoImportBox.IsChecked = prefs.AutoImportEnabled;
        var inboxPlatforms = prefs.AutoImportPlatforms.Split(',');
        foreach (var box in new[] { InboxDouyin, InboxChannels, InboxRed })
            box.IsChecked = inboxPlatforms.Contains((string)box.Tag);
        InboxState.Text = prefs.AutoImportEnabled && !_worker.IsLeader ? "由主窗口后台接收新成片。" :
            prefs.AutoImportEnabled ? _inbox.Status : "目录自动导入已暂停。";
        if (_loadPrefs)
        {
            WindowsBox.Text = prefs.Windows; Gap.Text = prefs.GapMinutes.ToString();
            DailyLimitBox.Text = prefs.DailyLimit?.ToString() ?? ""; AccountsPerPlatformBox.Text = prefs.AccountsPerPlatform.ToString();
            AiDouyin.IsChecked = prefs.DeclareAiDouyin; AiXhs.IsChecked = prefs.DeclareAiXiaohongshu; AiChannels.IsChecked = prefs.DeclareAiChannels;
            _loadPrefs = false;
        }
        RunnerStatus.Text = (_worker.IsLeader ? "发布执行器运行中" : "发布执行器待命") + " · MixCut 保持运行时按计划发布，可最小化到系统托盘。";
        var previous = AccountFilter.SelectedValue;
        AccountFilter.SelectedValuePath = "Key"; AccountFilter.DisplayMemberPath = "Value";
        AccountFilter.ItemsSource = new[] { KeyValuePair.Create(Guid.Empty, "全部账号") }.Concat(accounts.Select(a => KeyValuePair.Create(a.Id, $"{a.PlatformLabel} · {a.Name}")));
        AccountFilter.SelectedValue = previous ?? Guid.Empty;
        if (AccountFilter.SelectedIndex < 0) AccountFilter.SelectedIndex = 0;
        ApplyFilters(); DrawTimeline();
    }

    private async void ToggleAutoImport(object sender, RoutedEventArgs e)
    {
        AutoImportBox.IsEnabled = false;
        try { await _inbox.SetEnabledAsync(AutoImportBox.IsChecked == true); }
        catch (Exception ex) { Feedback.Text = ex.GetBaseException().Message; }
        finally { AutoImportBox.IsEnabled = true; await GuardRefresh(); }
    }

    private async void ChangeInboxPlatforms(object sender, RoutedEventArgs e)
    {
        var boxes = new[] { InboxDouyin, InboxChannels, InboxRed };
        var selection = boxes.Where(b => b.IsChecked == true).Select(b => (string)b.Tag).ToArray();
        foreach (var box in boxes) box.IsEnabled = false;
        try { await _inbox.SetPlatformsAsync(selection); }
        catch (Exception ex) { Feedback.Text = ex.GetBaseException().Message; }
        finally { await GuardRefresh(); foreach (var box in boxes) box.IsEnabled = true; }
    }

    private void ApplyFilters()
    {
        if (TasksGrid == null) return;
        var ids = SelectedIds().ToHashSet();
        var selectedAccount = AccountFilter.SelectedValue is Guid id ? id : Guid.Empty;
        var visible = _tasks.Where(t => (StateFilter.SelectedIndex <= 0 || t.StatusLabel == (string)StateFilter.SelectedItem)
            && (selectedAccount == Guid.Empty || t.AccountId == selectedAccount)
            && (!DateFilter.SelectedDate.HasValue || (t.ScheduledAt ?? t.CreatedAt).Date == DateFilter.SelectedDate.Value.Date)).ToList();
        TasksGrid.ItemsSource = visible;
        foreach (var t in visible.Where(t => ids.Contains(t.Id))) TasksGrid.SelectedItems.Add(t);
    }
    private Guid[] SelectedIds() => TasksGrid.SelectedItems.OfType<PublishTask>().Select(t => t.Id).ToArray();
    private void FilterChanged(object sender, RoutedEventArgs e) => ApplyFilters();
    private void ClearFilter(object sender, RoutedEventArgs e) { StateFilter.SelectedIndex = AccountFilter.SelectedIndex = 0; DateFilter.SelectedDate = null; }
    private void PreviewChanged(object sender, SelectionChangedEventArgs e) => DrawTimeline();
    private async void TabChanged(object sender, SelectionChangedEventArgs e)
    {
        if (e.OriginalSource == Tabs && IsLoaded && !_busy) await GuardRefresh();
    }
    private void DrawTimeline()
    {
        if (Timeline == null || PreviewDay.SelectedDate is not DateTime day) return;
        Timeline.Children.Clear(); Timeline.RowDefinitions.Clear(); Timeline.ColumnDefinitions.Clear();
        var dayTasks = _tasks.Where(t => t.ScheduledAt?.Date == day.Date && t.Status != "withdrawn" && t.AccountId != null).ToList();
        if (dayTasks.Count == 0) { Timeline.Children.Add(new TextBlock { Text = "当天暂无已排期任务。", Margin = new Thickness(4) }); return; }
        var hours = dayTasks.Select(t => t.ScheduledAt!.Value.Hour).ToList();
        int from = hours.Min(), to = hours.Max();
        Timeline.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(148) });
        for (int h = from; h <= to; h++) Timeline.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(130) });
        Timeline.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        void Put(UIElement item, int row, int col)
        { Grid.SetRow(item, row); Grid.SetColumn(item, col); Timeline.Children.Add(item); }
        Put(new TextBlock { Text = "账号 / 时间", Margin = new Thickness(4) }, 0, 0);
        for (int h = from; h <= to; h++) Put(new TextBlock { Text = $"{h:00}:00", Margin = new Thickness(4) }, 0, 1 + h - from);
        int index = 0;
        foreach (var account in _accountRows.Where(a => dayTasks.Any(t => t.AccountId == a.Id)))
        {
            index++; Timeline.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            Put(new TextBlock { Text = account.PlatformLabel + " · " + account.Name, Margin = new Thickness(4, 8, 4, 8), TextWrapping = TextWrapping.Wrap }, index, 0);
            foreach (var group in dayTasks.Where(t => t.AccountId == account.Id).OrderBy(t => t.ScheduledAt).GroupBy(t => t.ScheduledAt!.Value.Hour))
            {
                var cell = new StackPanel();
                foreach (var task in group)
                {
                    var button = new Button
                    {
                        Content = new TextBlock
                        {
                            Text = $"{task.ScheduledAt:HH:mm} {task.Title}" + (task.NeedsLogin ? "\n需要先扫码" : ""),
                            TextWrapping = TextWrapping.Wrap
                        },
                        Margin = new Thickness(2),
                        Padding = new Thickness(4),
                        ToolTip = task.StatusLabel
                    };
                    if (task.NeedsLogin) button.Background = Brushes.LemonChiffon;
                    button.Click += async (_, _) => await EditTask(task);
                    cell.Children.Add(button);
                }
                Put(cell, index, 1 + group.Key - from);
            }
        }
    }

    private async Task Action(Func<Task<string>> work)
    {
        if (_busy) return;
        _busy = true;
        try { Feedback.Text = await work(); await ReloadBoard(); }
        catch (Exception ex) { Feedback.Text = ex.GetBaseException().Message; }
        finally { _busy = false; }
    }
    private async void Refresh(object sender, RoutedEventArgs e) => await GuardRefresh();
    private async void ImportTasks(object sender, RoutedEventArgs e) => await Action(() =>
    {
        var dialog = new PublishImportWindow(_queue) { Owner = Window.GetWindow(this) };
        return Task.FromResult(dialog.ShowDialog() == true ? dialog.ImportResult : "已取消导入。");
    });
    private async void SavePolicy(object sender, RoutedEventArgs e) => await Action(async () =>
    {
        int? limit=null;
        if (!string.IsNullOrWhiteSpace(DailyLimitBox.Text))
        {
            if (!int.TryParse(DailyLimitBox.Text,out int n) || n < 1) throw new ArgumentException("每日上限须为正整数，或留空不限。");
            limit=n;
        }
        if (!int.TryParse(Gap.Text,out int gap) || gap < 0 || !int.TryParse(AccountsPerPlatformBox.Text,out int accounts) || accounts < 1)
            throw new ArgumentException("间隔须为非负整数，每平台账号数须为正整数。");
        await _queue.SavePolicyAsync(limit,gap,WindowsBox.Text,accounts,AiDouyin.IsChecked==true,AiXhs.IsChecked==true,AiChannels.IsChecked==true,DateTime.Now);
        return "已保存发布限制并重排自动任务。";
    });
    private async void PlanAll(object sender, RoutedEventArgs e) => await Plan(_tasks.Where(t => t.Status == "draft").Select(t => t.Id).ToArray());
    private async void PlanSelected(object sender, RoutedEventArgs e) => await Plan(SelectedIds());
    private Task Plan(Guid[] ids) => Action(async () =>
    {
        if (First.SelectedDate is not DateTime first || Last.SelectedDate is not DateTime last || !int.TryParse(Gap.Text, out int gap))
            throw new ArgumentException("请选择日期范围并填写最小间隔。");
        var results = await _queue.PlanAsync(ids, first, last, WindowsBox.Text, gap, DateTime.Now);
        var placed = results.Where(r => r.Time.HasValue).ToList();
        PreviewDay.SelectedDate = placed.Count > 0 ? placed.Min(r => r.Time)!.Value.Date : first;
        Tabs.SelectedItem = ScheduleTab;
        var failures = results.Where(r => !r.Time.HasValue).Select(r => _tasks.First(t => t.Id == r.TaskId).Title + " · " + r.Reason);
        return $"已排期 {placed.Count} 条，未排入 {results.Count - placed.Count} 条。" + string.Concat(failures.Select(s => "\n" + s));
    });
    private async void ConfirmRange(object sender, RoutedEventArgs e) => await Confirm(_tasks.Where(t => t.Status == "draft" && t.ScheduledAt?.Date >= First.SelectedDate && t.ScheduledAt?.Date <= Last.SelectedDate).Select(t => t.Id).ToArray());
    private async void ConfirmSelected(object sender, RoutedEventArgs e) => await Confirm(SelectedIds());
    private Task Confirm(Guid[] ids) => Action(async () =>
    {
        if (ids.Length == 0) return "没有选中待确认的已排期草稿。";
        var selected = _tasks.Where(t => ids.Contains(t.Id)).ToList();
        string preview = string.Join("\n", selected.Take(6).Select(t => $"{t.ScheduledAt:MM-dd HH:mm}　{t.PlatformLabel} · {t.AccountName}　{t.Title}"));
        int scans = selected.Count(t => t.NeedsLogin);
        int direct = selected.Count(t => t.DirectConnection && t.Platform == "douyin");
        if (!MixCutDialog.Confirm(Window.GetWindow(this), "确认按计划发布", $"共 {ids.Length} 个任务。确认后，MixCut 将在计划时间提交到这些账号。\n{preview}" +
            (direct > 0 ? $"\n其中 {direct} 条抖音任务使用本机直连网络。" : "") +
            (scans > 0 ? $"\n其中 {scans} 条视频号任务建议先扫码。" : ""), confirmText: "确认排期", cancelText: "返回预览")) return "已取消确认。";
        await _queue.ConfirmAsync(ids, DateTime.Now); return $"已确认 {ids.Length} 个任务。";
    });
    private async void EditSelected(object sender, RoutedEventArgs e) { if (TasksGrid.SelectedItem is PublishTask t) await EditTask(t); else Feedback.Text = "请先选择一个任务。"; }
    private Task EditTask(PublishTask t) => Action(() =>
    {
        if (t.Status is not ("draft" or "failed" or "confirmed")) return Task.FromResult("当前状态无法调整。");
        var edit = new PublishTaskEditor(_queue, t, _accountRows) { Owner = Window.GetWindow(this) };
        return Task.FromResult(edit.ShowDialog() == true ? "已保存为草稿，确认后进入队列。" : "已取消修改。");
    });
    private async void RetryFailed(object sender, RoutedEventArgs e) => await Action(async () =>
    {
        if (TasksGrid.SelectedItem is not PublishTask task || task.Status != "failed") return "请选择一个失败任务。";
        await _queue.RetryAndConfirmAsync(task.Id, DateTime.Now);
        return "已重新确认，等待发布执行器处理。";
    });
    private async void Withdraw(object sender, RoutedEventArgs e) => await Action(async () =>
    {
        var ids = SelectedIds();
        if (ids.Length == 0) return "请先选择任务。";
        if (!MixCutDialog.Confirm(Window.GetWindow(this), "撤回发布任务", $"撤回所选的 {ids.Length} 个任务？", confirmText: "撤回", cancelText: "取消")) return "已取消。";
        await _queue.WithdrawAsync(ids); return $"已撤回 {ids.Length} 个任务。";
    });
    private void OpenShot(object sender, RoutedEventArgs e)
    {
        if (TasksGrid.SelectedItem is PublishTask t && File.Exists(t.Screenshot)) Open(t.Screenshot);
        else Feedback.Text = "此任务没有可用的平台页面截图。";
    }
    private async void OpenPost(object sender, RoutedEventArgs e)
    {
        if (TasksGrid.SelectedItem is not PublishTask t || t.Status != "published")
        { Feedback.Text = "请选择已发布的作品。"; return; }
        await Action(async () =>
        {
            Feedback.Text = t.PostUrl.Length == 0 ? "正在平台作品管理中核对链接…" : "正在打开作品…";
            string link = await _accounts.FindPublishedLinkAsync(t.Id, default);
            if (!Uri.TryCreate(link, UriKind.Absolute, out var url) || url.Scheme != Uri.UriSchemeHttps)
                throw new InvalidOperationException("平台返回的作品链接无效。");
            Open(url.AbsoluteUri);
            return url.Host == "creator.douyin.com" ? "已打开抖音创作者中心的作品详情，浏览器需要登录对应账号。" : "已打开作品。";
        });
    }
    private void Open(string target)
    {
        try { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
        catch (Exception ex) { Feedback.Text = ex.GetBaseException().Message; }
    }
}
