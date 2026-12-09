using System.Drawing;
using System.IO;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Threading;
using MixCut.Services.Content;
using MixCut.Services.Publishing;
using MixCut.Utilities;
using Forms = System.Windows.Forms;

namespace MixCut.Views;

internal sealed class PublishingTray : IDisposable
{
    private readonly Window _window;
    private readonly PublishingWorker _worker;
    private readonly FeishuReviewWorker _feishu;
    private readonly Forms.NotifyIcon _icon;
    private readonly Icon? _image;
    private readonly Forms.ContextMenuStrip _menu = new();
    private readonly Forms.ToolStripMenuItem _verificationMenu = new("素材下载验证");
    private readonly ContentBridge _content;
    private readonly DispatcherTimer _verificationTimer = new() { Interval = TimeSpan.FromSeconds(12) };
    private readonly CancellationTokenSource _shutdown = new();
    private DateTime _materialStamp;
    private DateTime _nextMaterialReminder = DateTime.MinValue;
    private bool _checking;
    private string? _balloonPlatform;

    public PublishingTray(Window window, PublishingWorker worker, ContentBridge content, FeishuReviewWorker feishu)
    {
        _window = window; _worker = worker; _content = content; _feishu = feishu;
        if (Environment.ProcessPath is { } executable) _image = Icon.ExtractAssociatedIcon(executable);
        _icon = new Forms.NotifyIcon { Text = AppSettings.IsColleague ? "MixCut" : "MixCut 发布中心", Icon = _image ?? SystemIcons.Application, ContextMenuStrip = _menu };
        _menu.Items.Add("打开 MixCut", null, (_, _) => Restore());
        _verificationMenu.Visible = false;
        _menu.Items.Add(_verificationMenu);
        _menu.Items.Add("退出 MixCut", null, (_, _) => _window.Close());
        _icon.DoubleClick += (_, _) => Restore();
        _icon.BalloonTipClicked += (_, _) =>
        {
            if (_balloonPlatform is { } platform) OpenVerification(platform);
            else Restore();
        };
        _window.StateChanged += StateChanged;
        _worker.Notice += Notice;
        _feishu.Notice += FeishuNotice;
        _verificationTimer.Tick += (_, _) => CheckVerification();
        _verificationTimer.Start();
    }
    internal void StartInTray()
    {
        _icon.Visible = true;
        _window.Hide();
    }
    private void StateChanged(object? sender, EventArgs e)
    {
        if (_window.WindowState == WindowState.Minimized) { _icon.Visible = true; _window.Hide(); }
    }
    private void Restore()
    {
        _window.ShowInTaskbar = true; _window.ShowActivated = true;
        _window.Show(); _window.WindowState = WindowState.Normal; _window.Activate(); _icon.Visible = false;
    }
    private void Notice(string message) => _window.Dispatcher.InvokeAsync(() =>
    {
        if (_icon.Visible)
        {
            _balloonPlatform = null;
            _icon.ShowBalloonTip(5000, "MixCut 发布中心", message, Forms.ToolTipIcon.Info);
        }
    });

    private void FeishuNotice(string message) => _window.Dispatcher.InvokeAsync(() =>
    {
        if (_icon.Visible)
        {
            _balloonPlatform = null;
            _icon.ShowBalloonTip(6000, "飞书审核", message, Forms.ToolTipIcon.Warning);
        }
        else Components.ToastService.Show("飞书审核：" + message);
    });

    private async void CheckVerification()
    {
        if (AppSettings.IsColleague || _checking || _shutdown.IsCancellationRequested) return;
        var folder = Environment.GetEnvironmentVariable("MIXCUT_MATERIAL_SEARCH_DATA") ?? ReferenceMedia.DataDirectory();
        var path = Path.Combine(folder, "material-search.sqlite3");
        if (!File.Exists(path)) return;
        var stamp = new[] { File.GetLastWriteTimeUtc(path), File.GetLastWriteTimeUtc(path + "-wal") }.Max();
        if (stamp == _materialStamp && DateTime.UtcNow < _nextMaterialReminder) return;
        _checking = true;
        try
        {
            var state = await _content.RunAsync(new JsonObject { ["action"] = "v2-material-alerts", ["claim"] = true },
                _ => { }, _shutdown.Token);
            if (_shutdown.IsCancellationRequested) return;
            _materialStamp = stamp;
            _nextMaterialReminder = DateTime.UtcNow.AddHours(2);
            while (_verificationMenu.DropDownItems.Count > 0) _verificationMenu.DropDownItems[0].Dispose();
            foreach (var row in (state["pending"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
            {
                var platform = row["platform"]!.ToString();
                _verificationMenu.DropDownItems.Add("打开" + platform + "验证窗口", null, (_, _) => OpenVerification(platform));
            }
            _verificationMenu.Visible = _verificationMenu.DropDownItems.Count != 0;
            foreach (var row in (state["notifications"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
            {
                var platform = row["platform"]!.ToString();
                var message = platform + "需要验证。补镜正在使用其他来源。";
                if (_icon.Visible)
                {
                    _balloonPlatform = platform;
                    _icon.ShowBalloonTip(6000, "素材下载", message, Forms.ToolTipIcon.Info);
                }
                else Components.ToastService.Show(message, actionText: "打开验证", onAction: () => OpenVerification(platform));
            }
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        { Serilog.Log.Warning(ex, "无法读取素材下载验证状态"); }
        catch (OperationCanceledException) { }
        finally { _checking = false; }
    }

    private async void OpenVerification(string platform)
    {
        try
        {
            await _content.RunAsync(new JsonObject { ["action"] = "v2-material-verify", ["platform"] = platform },
                _ => { }, _shutdown.Token);
        }
        catch (OperationCanceledException) { }
        catch (Exception ex) { Restore(); Components.ToastService.Show(ex.Message); }
    }
    public void Dispose()
    {
        _verificationTimer.Stop();
        _shutdown.Cancel();
        _worker.Notice -= Notice; _feishu.Notice -= FeishuNotice; _window.StateChanged -= StateChanged;
        _icon.Visible = false; _icon.Dispose(); _menu.Dispose(); _image?.Dispose();
    }
}
