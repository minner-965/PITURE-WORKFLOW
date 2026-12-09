using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;
using MixCut.Services.Publishing;

namespace MixCut.Views;

public partial class PublishAccountsView : UserControl
{
    private readonly AccountService _accounts;
    private readonly PublishingWorker _worker;
    private List<PublishAccount> _rows = [];
    private CancellationTokenSource? _action;
    private CancellationTokenSource? _scan;
    public PublishAccountsView(AccountService accounts, PublishingWorker worker)
    {
        InitializeComponent();
        _accounts = accounts; _worker = worker;
        Platform.ItemsSource = new[] { "全部平台" }.Concat(PublishPlatforms.Names.Values);
        Platform.SelectedIndex = 0;
        BulkContent.ItemsSource = PublishContentTypes.Names.Select(x => KeyValuePair.Create(x.Key, "只发" + x.Value))
            .Append(KeyValuePair.Create(string.Join(',', PublishContentTypes.Names.Keys), "全部内容"));
        BulkContent.SelectedIndex = 0;
    }
    private async void OnLoaded(object sender, RoutedEventArgs e)
    {
        _worker.Changed += Changed;
        try { await Reload(); var prefs = await _accounts.GetPreferencesAsync(); CheckTime.Text = prefs.CheckTime;
            LoginCheckHours.Text = prefs.LoginCheckHours.ToString(); DouyinGapMinutes.Text = prefs.DouyinGapMinutes.ToString(); }
        catch (Exception ex) { Status.Text = ex.GetBaseException().Message; }
    }
    private void OnUnloaded(object sender, RoutedEventArgs e) => _worker.Changed -= Changed;
    private void Changed() => Dispatcher.InvokeAsync(async () =>
    {
        try { await Reload(); } catch (Exception ex) { Status.Text = ex.GetBaseException().Message; }
    });
    private async Task Reload()
    {
        var group = Group.SelectedItem as string;
        _rows = await _accounts.ListAsync();
        Group.ItemsSource = new[] { "全部分组" }.Concat(_rows.Select(a => a.Group).Where(g => g.Length > 0).Distinct());
        Group.SelectedItem = group;
        if (Group.SelectedIndex < 0) Group.SelectedIndex = 0;
        ApplyFilter();
    }
    private void Filter(object sender, SelectionChangedEventArgs e) => ApplyFilter();
    private void ApplyFilter()
    {
        if (Accounts == null) return;
        var previous = (Accounts.SelectedItem as PublishAccount)?.Id;
        var visible = _rows.Where(a => (Platform.SelectedIndex <= 0 || (string)Platform.SelectedItem == a.PlatformLabel) &&
            (Group.SelectedIndex <= 0 || (string)Group.SelectedItem == a.Group)).ToList();
        Accounts.ItemsSource = visible;
        Accounts.SelectedItem = visible.FirstOrDefault(a => a.Id == previous);
    }
    private async Task Work(Func<CancellationToken, Task<string>> action)
    {
        if (_action != null) { Status.Text = "已有操作正在进行。"; return; }
        using var cancel = new CancellationTokenSource();
        _action = cancel; CancelButton.IsEnabled = true;
        try { Status.Text = await action(cancel.Token); }
        catch (OperationCanceledException) { Status.Text = "已取消。"; }
        catch (Exception ex) { Status.Text = ex.GetBaseException().Message; }
        finally
        {
            _action = null; CancelButton.IsEnabled = false;
            try { await Reload(); } catch (Exception ex) { Status.Text = ex.GetBaseException().Message; }
        }
    }
    private PublishAccount? Selected()
    {
        if (Accounts.SelectedItem is PublishAccount a) return a;
        Status.Text = "请先选择一个账号。"; return null;
    }
    private string? ChoosePlatform()
    {
        var dialog = new Window { Title = "选择扫码平台", Owner = Window.GetWindow(this), Width = 340,
            SizeToContent = SizeToContent.Height, WindowStartupLocation = WindowStartupLocation.CenterOwner,
            ResizeMode = ResizeMode.NoResize };
        var panel = new StackPanel { Margin = new Thickness(20) };
        panel.Children.Add(new TextBlock { Text = "选择平台后扫码添加一个账号。", TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 12) });
        var options = new ComboBox { ItemsSource = new[] { "抖音", "小红书" }, SelectedIndex = 0, Margin = new Thickness(0,0,0,12) };
        panel.Children.Add(options);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var stop = new Button { Content = "取消", Margin = new Thickness(0,0,8,0), IsCancel = true };
        var start = new Button { Content = "扫码", IsDefault = true };
        start.Click += (_, _) => dialog.DialogResult = true;
        buttons.Children.Add(stop); buttons.Children.Add(start); panel.Children.Add(buttons); dialog.Content = panel;
        return dialog.ShowDialog() == true ? ((string)options.SelectedItem == "抖音" ? "douyin" : "xiaohongshu") : null;
    }
    private async Task<PublishingReply?> ScanOne(Guid id, CancellationToken token)
    {
        using var current = CancellationTokenSource.CreateLinkedTokenSource(token);
        _scan = current; SkipScanButton.IsEnabled = true;
        try { return await _accounts.AuthenticateAsync(id, true, current.Token); }
        catch (OperationCanceledException) when (!token.IsCancellationRequested) { return null; }
        finally { _scan = null; SkipScanButton.IsEnabled = false; }
    }
    private async void AddAccount(object sender, RoutedEventArgs e)
    {
        string? platform = ChoosePlatform();
        if (platform is null) { Status.Text = "已取消添加。"; return; }
        await Work(async token =>
        {
            Status.Text = "请在平台窗口扫码。";
            var outcome = await SingleAccountScan.RunAsync(platform, a => _accounts.SaveAsync(a),
                ScanOne, _accounts.DeletePendingScanAsync, token);
            if (outcome.AccountId is { } id)
            {
                Platform.SelectedIndex = 0; Group.SelectedIndex = 0;
                await Reload(); Accounts.SelectedItem = _rows.FirstOrDefault(a => a.Id == id);
            }
            return outcome.Message;
        });
    }
    private async void EditAccount(object sender, RoutedEventArgs e) { if (Selected() is { } a) await Edit(a); }
    private Task Edit(PublishAccount a) => Work(_ =>
    {
        var dialog = new AccountEditorWindow(_accounts, a) { Owner = Window.GetWindow(this) };
        return Task.FromResult(dialog.ShowDialog() == true ? "已保存账号。" : "已取消。");
    });
    private async void DeleteAccount(object sender, RoutedEventArgs e)
    {
        if (Selected() is not { } a || MessageBox.Show(Window.GetWindow(this), $"删除「{a.Name}」及其本机登录状态？", "删除账号",
            MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
        await Work(async _ => { await _accounts.DeleteAsync(a.Id); return "已删除账号。"; });
    }
    private async void Import(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFileDialog { Filter = "CSV 文件 (*.csv)|*.csv" };
        if (dialog.ShowDialog(Window.GetWindow(this)) != true) return;
        await Work(async _ => { var r = await _accounts.ImportAsync(dialog.FileName); return $"已导入 {r.Added} 个账号，跳过 {r.Skipped} 个重复账号。"; });
    }
    private async void Login(object sender, RoutedEventArgs e)
    {
        var selected = Accounts.SelectedItems.OfType<PublishAccount>().ToList();
        if (selected.Count == 0) { Status.Text = "请先选择一个或多个账号。"; return; }
        await Work(async token =>
        {
            var errors = new List<string>(); var completed = new List<string>();
            for (int i = 0; i < selected.Count; i++)
            {
                token.ThrowIfCancellationRequested();
                var a = selected[i];
                Status.Text = $"请扫码 {i + 1}/{selected.Count}：{a.PlatformLabel} · {a.Name}。";
                var reply = await ScanOne(a.Id, token);
                if (reply == null) errors.Add($"{a.Name}：已跳过");
                else if (!reply.Ok) errors.Add($"{a.Name}：{reply.Error}");
                else completed.Add(reply.Text("account_name") ?? a.Name);
            }
            return $"已登录：{string.Join("、", completed)}" + (errors.Count == 0 ? "" : "\n" + string.Join("\n", errors));
        });
    }

    private async void Check(object sender, RoutedEventArgs e) => await Work(async token =>
    {
        var rows = ((IEnumerable<PublishAccount>?)Accounts.ItemsSource ?? []).ToList();
        if (rows.Count == 0) return "当前筛选范围内没有账号。";
        var issues = await _accounts.CheckBatchAsync(rows, new Progress<string>(s => Status.Text = s), token);
        return issues.Count == 0 ? $"{rows.Count} 个账号均已登录。" : $"已检查 {rows.Count} 个账号。\n" + string.Join("\n", issues);
    });
    private async void ApplyContentTypes(object sender, RoutedEventArgs e) => await Work(async _ =>
    {
        var ids=Accounts.SelectedItems.OfType<PublishAccount>().Select(a=>a.Id).ToArray();
        if (BulkContent.SelectedValue is not string types || ids.Length==0) return "请先选择账号和内容类型。";
        await _accounts.SetContentTypesAsync(ids,types); return $"已更新 {ids.Length} 个账号的发布内容。";
    });
    private async void SaveTime(object sender, RoutedEventArgs e) => await Work(async _ =>
    {
        await _accounts.SetCheckTimeAsync(CheckTime.Text); return "已保存每日检查时间。";
    });
    private async void SaveCadence(object sender, RoutedEventArgs e) => await Work(async _ =>
    {
        if (!int.TryParse(DouyinGapMinutes.Text, out var gap) || !int.TryParse(LoginCheckHours.Text, out var hours))
            throw new ArgumentException("请填写整数间隔。");
        await _accounts.SetCadenceAsync(gap,hours); return "已保存发布和后台登录检查间隔。";
    });
    private void SkipScan(object sender, RoutedEventArgs e) => _scan?.Cancel();
    private void Cancel(object sender, RoutedEventArgs e) => _action?.Cancel();
}
