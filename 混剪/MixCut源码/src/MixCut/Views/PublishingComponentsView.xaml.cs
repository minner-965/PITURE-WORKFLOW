using System.Windows;
using System.Windows.Controls;
using MixCut.Services.Publishing;
using Serilog;

namespace MixCut.Views;

public partial class PublishingComponentsView : UserControl
{
    internal SidecarService Service { get; set; } = new();
    private CancellationTokenSource? _operation;
    private bool _initialized;

    public PublishingComponentsView() => InitializeComponent();

    private async void OnLoaded(object sender, RoutedEventArgs e)
    {
        if (_initialized) return;
        _initialized = true;
        if (Window.GetWindow(this) is { } window)
            window.Closed += (_, _) => _operation?.Cancel();
        await RunAsync(install: false);
    }

    private async void OnInstall(object sender, RoutedEventArgs e) => await RunAsync(install: true);
    private async void OnCheck(object sender, RoutedEventArgs e) => await RunAsync(install: false);
    private void OnCancel(object sender, RoutedEventArgs e) => _operation?.Cancel();

    private async Task RunAsync(bool install)
    {
        if (_operation != null) return;
        using var operation = new CancellationTokenSource();
        _operation = operation;
        InstallButton.IsEnabled = CheckButton.IsEnabled = false;
        CancelButton.IsEnabled = true;
        Activity.Visibility = Visibility.Visible;
        Activity.IsIndeterminate = true;
        LogOutput.Clear();
        Summary.Text = install ? "正在安装并验证发布组件…" : "正在检查发布环境…";
        PythonResult.Text = SauResult.Text = BrowserResult.Text = "待检查";
        var progress = new Progress<string>(line =>
        {
            if (_operation == operation) WriteLog(Describe(line));
        });
        try
        {
            var report = install ? await Service.InstallAsync(progress, operation.Token)
                                 : await Service.CheckAsync(progress, operation.Token);
            Summary.Text = report.Ok ? "发布环境正常" : Describe(report.Error);
            SetCheck(PythonResult, report.Data.GetValueOrDefault("python"));
            SetCheck(SauResult, report.Data.GetValueOrDefault("sau"));
            SetCheck(BrowserResult, report.Data.GetValueOrDefault("chromium"));
            WriteLog(Summary.Text);
        }
        catch (OperationCanceledException)
        {
            Summary.Text = "已取消本次操作。";
            WriteLog(Summary.Text);
        }
        catch (Exception ex)
        {
            Log.Warning(ex, "Publishing settings failed");
            Summary.Text = "无法检查发布环境，请重新检查或修复。";
            WriteLog(Summary.Text);
        }
        finally
        {
            _operation = null;
            Activity.IsIndeterminate = false;
            Activity.Visibility = Visibility.Hidden;
            InstallButton.IsEnabled = CheckButton.IsEnabled = true;
            CancelButton.IsEnabled = false;
        }
    }

    private void WriteLog(string message)
    {
        LogOutput.AppendText(message + Environment.NewLine);
        LogOutput.ScrollToEnd();
    }

    private static void SetCheck(TextBlock label, ComponentCheck? check)
    {
        label.Text = check switch
        {
            { Ok: true } => "正常 · " + check.Version,
            { Ok: false } => "需要修复 · " + check.Error,
            _ => "尚未验证"
        };
    }

    private static string Describe(string message) => message switch
    {
        "Verifying offline package (SHA-256)..." => "正在校验离线安装包…",
        "Extracting Python, social-auto-upload and Chromium..." => "正在解压 Python、发布工具及浏览器…",
        "Creating private Python 3.12 environment..." => "正在创建专用 Python 3.12 环境…",
        "Checking upstream modules and starting a local Chromium page..." => "正在加载发布工具，并启动本地浏览器测试页…",
        "Checking installed components..." => "正在检查现有安装…",
        "Installed components are ready." or "Publishing components are ready." => "已验证全部组件。",
        "The installed release requires repair." => "检测到安装损坏，正在修复。",
        "Another component installation is running." => "另一个安装任务正在运行，请稍后重新检查。",
        "An unused release will be cleaned on the next repair." => "旧版本正在使用，将在以后修复时清理。",
        _ when message.StartsWith("Offline component package missing") => "离线安装包缺失，请恢复程序目录中的 sidecar 文件夹。",
        _ when message.StartsWith("Offline package checksum") || message.StartsWith("Invalid package checksum") => "离线安装包校验失败，请从完整程序包恢复。",
        _ when message.StartsWith("New release failed") => "新安装的发布组件自检失败，请查看上方运行日志。",
        _ when message.StartsWith("Private venv") => "创建专用 Python 环境失败，请检查磁盘空间和写入权限。",
        _ when message.StartsWith("Upstream configuration") => "发布工具配置失败，请检查当前用户的目录权限。",
        _ => message
    };
}
