using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using MixCut.Services.Content;

namespace MixCut.Services.Dubbing;

/// <summary>调用内容生产的唯一字幕显示规则，按字幕批量处理。</summary>
internal static class CaptionDisplay
{
    internal static async Task<string[]> TransformAsync(IReadOnlyList<string> lines, CancellationToken ct)
    {
        if (lines.Count == 0) return [];
        var root = ReferenceMedia.Workspace();
        var code = root is null ? Path.Combine(AppContext.BaseDirectory, "Resources", "Brand") : Path.Combine(root, "矩阵制片", "content");
        var factoryPython = root is null ? null : Path.Combine(root, "WHFactory", "runtime", "python", "python.exe");
        var python = factoryPython is not null && File.Exists(factoryPython) ? factoryPython : ContentBridge.InstalledPython();
        if (!File.Exists(Path.Combine(code, "caption_display.py")) || !File.Exists(python))
            throw new InvalidOperationException("字幕显示组件不可用，请检查内容生产组件安装。");
        var info = new ProcessStartInfo(python)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = new UTF8Encoding(false),
            StandardErrorEncoding = new UTF8Encoding(false),
        };
        foreach (var arg in new[] { "-B", "-X", "utf8", "-c", "import sys,json;sys.path.insert(0,sys.argv[1]);from caption_display import display_captions;print(json.dumps(display_captions(json.load(sys.stdin)),ensure_ascii=False))", code })
            info.ArgumentList.Add(arg);
        using var process = Process.Start(info) ?? throw new InvalidOperationException("无法启动字幕显示组件。");
        using var cancel = ct.Register(() => { try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { } });
        var output = process.StandardOutput.ReadToEndAsync(ct);
        var errors = process.StandardError.ReadToEndAsync(ct);
        await process.StandardInput.WriteAsync(JsonSerializer.Serialize(lines));
        process.StandardInput.Close();
        await process.WaitForExitAsync(ct);
        var raw = await output;
        var diagnostic = await errors;
        if (process.ExitCode != 0) throw new InvalidOperationException("字幕显示处理失败：" + diagnostic);
        var result = JsonSerializer.Deserialize<string[]>(raw);
        if (result is null || result.Length != lines.Count) throw new InvalidDataException("字幕显示组件返回的条数不匹配。");
        return result;
    }
}
