using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using MixCut.Infrastructure;
using MixCut.Utilities;
using Serilog;

namespace MixCut.Services.Publishing;

public sealed record ComponentCheck(bool Ok, string? Version, string? Error);
public sealed record PublishingReply(bool Ok, JsonElement Data, string Error)
{
    internal static PublishingReply Failed(string reason) => new(false, default, reason);
    public bool? LoggedIn => Data.ValueKind == JsonValueKind.Object && Data.TryGetProperty("logged_in", out var value)
        && value.ValueKind is JsonValueKind.True or JsonValueKind.False ? value.GetBoolean() : null;
    public string? Text(string name) => Data.ValueKind == JsonValueKind.Object && Data.TryGetProperty(name, out var value)
        && value.ValueKind == JsonValueKind.String ? value.GetString() : null;
}
public sealed record SidecarReport(bool Ok, Dictionary<string, ComponentCheck> Data, string Error)
{
    internal static SidecarReport Failed(string message) => new(false, new(), message);
}

public interface IPublishTransport
{
    Task<PublishingReply> ExecuteAsync(IReadOnlyList<string> command, TimeSpan timeout, IProgress<string>? log, CancellationToken token);
}

public sealed class SidecarService : IPublishTransport
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly string _root;
    private readonly string _package;
    private readonly TimeSpan _installationTimeout;

    public SidecarService() : this(
        Path.Combine(AppPaths.Root, "sidecar"),
        Path.Combine(AppContext.BaseDirectory, "sidecar"))
    { }

    internal SidecarService(string root, string package, TimeSpan? installationTimeout = null)
    {
        _root = Path.GetFullPath(root);
        _package = Path.GetFullPath(package);
        _installationTimeout = installationTimeout ?? TimeSpan.FromMinutes(10);
    }

    internal void RemoveLocalSession(string platform, Guid id)
    {
        string key = platform == "channels" ? "tencent" : PublishPlatforms.Parse(platform);
        string file = Path.Combine(_root, "state", "cookies", $"{key}_{id:N}.json");
        if (File.Exists(file)) File.Delete(file);
    }

    public async Task<SidecarReport> CheckAsync(IProgress<string>? log, CancellationToken token) =>
        CheckResults(AsComponents(await ExecuteAsync(["env-check"], TimeSpan.FromSeconds(45), log, token).ConfigureAwait(false)));

    public async Task<PublishingReply> ExecuteAsync(IReadOnlyList<string> command, TimeSpan timeout, IProgress<string>? log, CancellationToken token)
    {
        string pointer = Path.Combine(_root, "current.txt");
        if (!File.Exists(pointer))
            return PublishingReply.Failed("发布组件尚未安装。请点击「安装 / 修复」。");

        try
        {
            string id = (await File.ReadAllTextAsync(pointer, token).ConfigureAwait(false)).Trim();
            if (!Regex.IsMatch(id, @"\A[0-9a-f]{16}\z", RegexOptions.CultureInvariant))
                return PublishingReply.Failed("安装记录损坏。请点击「安装 / 修复」。");
            string release = Path.Combine(_root, "releases", id);
            string python = Path.Combine(release, "venv", "Scripts", "python.exe");
            string entry = Path.Combine(release, "mixcut_sidecar.py");
            if (!File.Exists(python) || !File.Exists(entry))
                return PublishingReply.Failed("已安装的发布组件缺少文件。请点击「安装 / 修复」。");
            if (command[0] != "env-check")
            {
                foreach (string name in new[] { "publishing.py", "publish_events.py", "publish_receipt.py", "mixcut_sidecar.py", "apply_patches.py", "douyin_profile.py" })
                {
                    string installed = Path.Combine(release, name), shipped = Path.Combine(_package, name);
                    if (!File.Exists(installed) || !File.Exists(shipped))
                        return PublishingReply.Failed("请先在「设置 → 发布组件」点击「安装 / 修复」更新发布组件。");
                    var local = await File.ReadAllBytesAsync(installed, token).ConfigureAwait(false);
                    var packaged = await File.ReadAllBytesAsync(shipped, token).ConfigureAwait(false);
                    if (!local.AsSpan().SequenceEqual(packaged))
                        return PublishingReply.Failed("请先在「设置 → 发布组件」点击「安装 / 修复」更新发布组件。");
                }
            }
            return await RunProtocolAsync(python, ["-I", "-B", entry, .. command], release, timeout, log, token, Path.GetDirectoryName(_root)).ConfigureAwait(false);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            Log.Warning(ex, "Cannot read the publishing component");
            return PublishingReply.Failed("无法读取发布组件。请检查当前 Windows 用户的文件权限。");
        }
    }

    public async Task<SidecarReport> InstallAsync(IProgress<string>? log, CancellationToken token)
    {
        string script = Path.Combine(_package, "setup.ps1");
        if (!File.Exists(script))
            return SidecarReport.Failed("安装脚本缺失，请恢复 MixCut 程序目录中的 sidecar 文件夹。");
        string shell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
        var report = await RunAsync(shell, ["-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", script, "-Root", _root], _package, _installationTimeout, log, token).ConfigureAwait(false);
        return CheckResults(report);
    }

    internal static SidecarReport CheckResults(SidecarReport report)
    {
        if (report.Ok && new[] { "python", "sau", "chromium" }.Any(name =>
                report.Data.GetValueOrDefault(name) is not { Ok: true, Version.Length: > 0 }))
            return SidecarReport.Failed("发布组件返回了不完整的自检结果。请点击「安装 / 修复」。");
        return report;
    }

    internal static async Task<SidecarReport> RunAsync(string executable, IReadOnlyList<string> args,
        string directory, TimeSpan timeout, IProgress<string>? log, CancellationToken token) =>
        AsComponents(await RunProtocolAsync(executable, args, directory, timeout, log, token).ConfigureAwait(false));

    private static SidecarReport AsComponents(PublishingReply reply)
    {
        if (reply.Data.ValueKind != JsonValueKind.Object) return SidecarReport.Failed(reply.Error);
        try { return new(reply.Ok, reply.Data.Deserialize<Dictionary<string, ComponentCheck>>(JsonOptions) ?? new(), reply.Error); }
        catch (JsonException) { return SidecarReport.Failed("发布组件返回了异常的自检数据。请重新安装。"); }
    }

    private static async Task<PublishingReply> RunProtocolAsync(string executable, IReadOnlyList<string> args,
        string directory, TimeSpan timeout, IProgress<string>? log, CancellationToken token, string? dataRoot = null)
    {
        token.ThrowIfCancellationRequested();
        var info = new ProcessStartInfo(executable)
        {
            WorkingDirectory = directory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        if (dataRoot is not null) info.Environment["MIXCUT_DATA_ROOT"] = dataRoot;
        foreach (string arg in args) info.ArgumentList.Add(arg);
        using var process = new Process { StartInfo = info };
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(token);
        limit.CancelAfter(timeout);
        try
        {
            process.Start();
            ChildProcessTracker.AddProcess(process);
            var stdout = process.StandardOutput.ReadToEndAsync(limit.Token);
            var errors = ReadDiagnosticsAsync(process.StandardError, log, limit.Token);
            await Task.WhenAll(stdout, errors, process.WaitForExitAsync(limit.Token))
                .WaitAsync(limit.Token).ConfigureAwait(false);
            string payload = (await stdout.ConfigureAwait(false)).Trim();
            if (payload.Contains('\n') || payload.Length == 0)
                throw new InvalidDataException("Expected one JSON line");
            using var json = JsonDocument.Parse(payload);
            var root = json.RootElement;
            if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("ok", out var ok) ||
                ok.ValueKind is not (JsonValueKind.True or JsonValueKind.False) ||
                !root.TryGetProperty("data", out var data) || data.ValueKind != JsonValueKind.Object ||
                !root.TryGetProperty("error", out var detail) || detail.ValueKind != JsonValueKind.String ||
                process.ExitCode is < 0 or > 2 || ok.GetBoolean() != (process.ExitCode == 0))
                throw new InvalidDataException("Mismatched status or exit code");
            return new PublishingReply(ok.GetBoolean(), data.Clone(), detail.GetString()!);
        }
        catch (OperationCanceledException)
        {
            try { if (!process.HasExited) process.Kill(entireProcessTree: true); }
            catch (Exception ex) when (ex is InvalidOperationException or Win32Exception)
            { Log.Debug(ex, "Publishing process already exited"); }
            token.ThrowIfCancellationRequested();
            return PublishingReply.Failed($"发布组件在 {timeout.TotalSeconds:0} 秒内未响应，已结束本次操作。可以重新检查。");
        }
        catch (Exception ex) when (ex is InvalidDataException or JsonException or IOException or Win32Exception or InvalidOperationException)
        {
            Log.Warning(ex, "Publishing component failed to start or return a valid result");
            return PublishingReply.Failed("发布组件启动失败或异常退出。请查看运行日志，再点击「安装 / 修复」。");
        }
    }

    private static async Task ReadDiagnosticsAsync(StreamReader reader, IProgress<string>? progress,
        CancellationToken token)
    {
        while (await reader.ReadLineAsync(token).ConfigureAwait(false) is { } line)
        {
            if (line.Length == 0) continue;
            string message = line.Length <= 1500 ? line : line[..1500];
            Log.Information("Publishing component: {Diagnostic}", message);
            progress?.Report(message);
        }
    }
}
