using System.IO;
using System.Text.Json.Nodes;
using Serilog;

namespace MixCut.Services.Content;

internal static class ProductionSyncStatus
{
    public static async Task<string[]> CheckAsync(ContentBridge bridge, CancellationToken token)
    {
        var result = await bridge.RunAsync(new JsonObject
        {
            ["action"] = "v2-check-sync",
            ["install"] = AppContext.BaseDirectory
        }, _ => { }, token);
        var issues = result["issues"] as JsonArray ?? throw new InvalidDataException("同步检查未返回检查结果");
        return issues.OfType<JsonObject>()
            .Select(row => $"{row["message"]}　{row["path"]}").ToArray();
    }

    public static async Task ReportAtStartupAsync(ContentBridge bridge)
    {
        if (ReferenceMedia.Workspace() is null) return;
        try
        {
            var issues = await CheckAsync(bridge, CancellationToken.None);
            if (issues.Length == 0) return;
            Log.Warning("[ProductionSync] {Issues}", string.Join(Environment.NewLine, issues));
            Views.Shared.ToastCenter.Shared.Show(
                $"生产设置有 {issues.Length} 项需同步。{issues[0]}。详情见「爆款对标与仿写 → 检查同步」。",
                Views.Shared.ToastStyle.Warning, 12);
        }
        catch (Exception ex)
        {
            Log.Warning(ex, "[ProductionSync] 启动检查失败");
            Views.Shared.ToastCenter.Shared.Show("生产同步检查未完成，可在「爆款对标与仿写」重新检查。",
                Views.Shared.ToastStyle.Warning, 10);
        }
    }
}
