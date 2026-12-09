using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using MixCut.Infrastructure;
using MixCut.Services.AI;
using MixCut.Utilities;

namespace MixCut.Services.Content;

internal sealed class ContentBridge(AppSettings settings, AIProviderManager providers, BenchmarkAnalysisService analysis, bool brandOnly = false)
{
    internal static string InstalledPython()
    {
        var root = Path.Combine(AppPaths.Root, "sidecar");
        var pointer = Path.Combine(root, "current.txt");
        var id = File.Exists(pointer) ? File.ReadAllText(pointer).Trim() : "";
        if (System.Text.RegularExpressions.Regex.IsMatch(id, "^[a-f0-9]{16}$"))
        {
            var python = Path.Combine(root, "releases", id, "venv", "Scripts", "python.exe");
            if (File.Exists(python)) return python;
        }
        throw new DirectoryNotFoundException("请运行 cli-anything-mixcut setup check 核对 Python 运行环境。");
    }

    internal static string ResolvePython(string? workspace)
    {
        var configured = PortablePaths.Get("studio_python");
        if (!string.IsNullOrWhiteSpace(configured))
        {
            if (!File.Exists(configured)) throw new FileNotFoundException("设置中的 studio_python 路径不存在。", configured);
            return configured;
        }
        var workspacePython = workspace is null ? null
            : Path.Combine(workspace, "WechatVideo", "_kit", "runtime", "python", "python.exe");
        if (File.Exists(workspacePython)) return workspacePython!;
        var studio = Path.Combine(PortablePaths.Workspace, "万物荟", "WWHP", "tools", "studio-python", "python.exe");
        return File.Exists(studio) ? studio : InstalledPython();
    }

    public async Task<JsonObject> RunAsync(JsonObject request, Action<string> progress, CancellationToken ct)
    {
        if (request.ContainsKey("app_secret")) throw new ArgumentException("请在设置中管理飞书 App Secret。");
        string? feishuSecret = null;
        if (request["action"]?.ToString() == "v2-pipeline-step")
        {
            feishuSecret = settings.GetFeishuSecret();
            if (!string.IsNullOrEmpty(feishuSecret))
            {
                request = (JsonObject)request.DeepClone();
                request["app_secret"] = feishuSecret;
            }
        }
        var root = ReferenceMedia.Workspace();
        if (brandOnly && root != null && !File.Exists(Path.Combine(root, "矩阵制片", "content", "brand_studio.py")))
            root = null;
        var code = root == null ? Path.Combine(AppContext.BaseDirectory, "Resources", "Brand") : Path.Combine(root, "矩阵制片", "content");
        var python = ResolvePython(root);
        var utf8 = new UTF8Encoding(false);
        var info = new ProcessStartInfo(python)
        {
            WorkingDirectory = root ?? AppContext.BaseDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = utf8,
            StandardOutputEncoding = utf8,
            StandardErrorEncoding = utf8,
        };
        foreach (var arg in new[] { "-B", "-X", "utf8", Path.Combine(code, brandOnly ? "brand_studio.py" : "studio.py") })
            info.ArgumentList.Add(arg);
        info.Environment["PYTHONIOENCODING"] = "utf-8";
        AppSettings.ConfigureWorkstationEnvironment(info.Environment);
        info.Environment["MIXCUT_CONTENT_NATIVE_DB"] = AppPaths.DatabaseFile;
        var configuredAi = Enum.GetValues<AIProviderType>().Any(settings.HasApiKey);
        var provider = configuredAi ? providers.CurrentProvider() : null;
        info.Environment["MIXCUT_CONTENT_BIN"] = BundledBinaries.BinDirectory;
        info.Environment["MIXCUT_CONTENT_PROMPTS"] = Path.Combine(AppContext.BaseDirectory, "Resources", "Prompts");
        info.Environment["MIXCUT_CONTENT_NATIVE_MEDIA"] = "1";
        info.Environment["MIXCUT_CONTENT_VISION"] = provider?.SupportsImages == true ? "1" : "0";
        if (root == null)
        {
            if (!info.Environment.ContainsKey("MIXCUT_CONTENT_DATA"))
                info.Environment["MIXCUT_CONTENT_DATA"] = Path.Combine(AppPaths.Root, "内容生产数据");
        }
        info.Environment["MIXCUT_CONTENT_AI"] = configuredAi ? "native" : "local";
        using var process = Process.Start(info) ?? throw new InvalidOperationException("内容生产服务启动失败");
        ChildProcessTracker.AddProcess(process);
        using var cancel = ct.Register(() =>
        {
            try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { }
        });
        var errors = process.StandardError.ReadToEndAsync();
        await process.StandardInput.WriteLineAsync(request.ToJsonString());
        JsonObject? result = null;
        string? error = null;
        while (await process.StandardOutput.ReadLineAsync(ct) is { } line)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            var msg = JsonNode.Parse(line)?.AsObject() ?? throw new InvalidDataException("内容服务返回空数据");
            if (msg["progress"] is { } step)
                progress(feishuSecret is null ? step.ToString() : FeishuNativeBridge.RedactDiagnostic(step.ToString(), feishuSecret));
            else if (msg["benchmark_media"] is JsonObject media)
            {
                JsonObject reply;
                try { reply = await analysis.ReadMediaAsync(media, progress, ct); }
                catch (Exception ex) when (!ct.IsCancellationRequested) { reply = new() { ["error"] = ex.Message }; }
                await process.StandardInput.WriteLineAsync(reply.ToJsonString());
            }
            else if (msg["ai"] is { } prompt)
            {
                JsonObject reply = new();
                try
                {
                    if (provider == null) throw new InvalidOperationException("请在设置中配置 AI 服务。");
                    reply["answer"] = msg["frames"] is JsonArray { Count: > 0 } frames && provider.SupportsImages
                        ? await provider.GenerateWithImagesAsync(prompt.ToString(), await analysis.ReadFramesAsync(frames, ct), ct)
                        : await provider.GenerateTextAsync(prompt.ToString(), ct);
                }
                catch (Exception ex) when (!ct.IsCancellationRequested) { reply["error"] = ex.Message; }
                await process.StandardInput.WriteLineAsync(reply.ToJsonString());
            }
            else if (msg["error"] is { } message) error = message.ToString();
            else if (msg["result"] is JsonObject value) result = value;
        }
        await process.WaitForExitAsync(ct);
        ct.ThrowIfCancellationRequested();
        var diagnostics = await errors;
        if (feishuSecret is not null)
        {
            if (result is not null && FeishuNativeBridge.ContainsSecret(result, feishuSecret))
                throw new InvalidOperationException("内容生产服务返回了敏感数据，已阻止显示。");
            if (error is not null) error = FeishuNativeBridge.RedactDiagnostic(error, feishuSecret);
            diagnostics = FeishuNativeBridge.RedactDiagnostic(diagnostics, feishuSecret);
        }
        if (error != null || result == null || process.ExitCode != 0)
            throw new InvalidOperationException(error ?? (diagnostics.Length > 0 ? diagnostics : "内容生产服务中断，请刷新后重试"));
        return result;
    }
}
