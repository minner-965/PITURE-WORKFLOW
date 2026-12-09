using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json.Nodes;
using MixCut.Utilities;

namespace MixCut.Services.Content;

/// <summary>WPF 和 CLI 共用；飞书密钥只经匿名 stdin 传递。</summary>
internal static class FeishuNativeBridge
{
    private static readonly HashSet<string> Actions = ["v2-feishu-settings", "v2-feishu-save", "v2-feishu-test", "v2-feishu-push", "v2-feishu-submit", "v2-feishu-sync", "v2-feishu-status", "v2-feishu-resolve", "v2-feishu-row"];
    internal static string RedactDiagnostic(string text, string? secret)
    {
        if (!string.IsNullOrEmpty(secret)) text=text.Replace(secret,"[已隐藏]",StringComparison.Ordinal);
        text=System.Text.RegularExpressions.Regex.Replace(text,@"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+","$1[已隐藏]");
        text=System.Text.RegularExpressions.Regex.Replace(text,@"(?i)((?:set-)?cookie[\x22\x27]?\s*[:=]\s*)[^\r\n]+","$1[已隐藏]");
        text=System.Text.RegularExpressions.Regex.Replace(text,@"(?i)((?:app[_-]?secret|secret|token|(?:tenant|user|refresh|access)[_-]?token|api[_-]?key|authorization|password)[\x22\x27]?\s*[:=]\s*[\x22\x27]?)[^\s,;\x22\x27}&]+","$1[已隐藏]");
        text=text.Replace('\r',' ').Replace('\n',' ');
        return text.Length<=800 ? text : text[..800];
    }
    internal static bool ContainsSecret(JsonNode? node, string secret)
    {
        if (node is JsonObject obj) return obj.Any(x => x.Key.Contains(secret,StringComparison.Ordinal) || ContainsSecret(x.Value,secret));
        if (node is JsonArray arr) return arr.Any(x=>ContainsSecret(x,secret));
        return node is JsonValue value && value.TryGetValue<string>(out var text) && text.Contains(secret,StringComparison.Ordinal);
    }
    internal sealed record Prepared(JsonObject Request, string Action, string? Supplied, bool ClearSecret);
    internal static Prepared PrepareRequest(JsonObject input, bool hasSecret)
    {
        var request=(JsonObject)input.DeepClone();
        var action=request["action"]?.GetValue<string>() ?? "";
        if (!Actions.Contains(action)) throw new ArgumentException("不支持的飞书操作。");
        var supplied=request["app_secret"]?.GetValue<string>();
        request.Remove("app_secret");
        if (!string.IsNullOrWhiteSpace(supplied) && action != "v2-feishu-save" && action != "v2-feishu-test")
            throw new ArgumentException("此操作不接受密钥输入。");
        var clearSecret=request["clear_secret"]?.GetValue<bool>()==true;
        if (clearSecret && action!="v2-feishu-save") throw new ArgumentException("此操作不能清除密钥。");
        if (clearSecret && !string.IsNullOrWhiteSpace(supplied)) throw new ArgumentException("请只选择替换或清除密钥。");
        request.Remove("clear_secret");
        if (action=="v2-feishu-save") request["has_secret"]=!clearSecret && (!string.IsNullOrWhiteSpace(supplied)||hasSecret);
        return new(request,action,supplied,clearSecret);
    }
    internal static void CommitSecretAfterSave(Prepared prepared, JsonObject result, Action<string> save, Action remove)
    {
        if (prepared.Action!="v2-feishu-save" || result["ok"]?.GetValue<bool>()==false) return;
        if (prepared.ClearSecret) remove();
        else if (!string.IsNullOrWhiteSpace(prepared.Supplied)) save(prepared.Supplied);
    }
    public static async Task<JsonObject> RunAsync(AppSettings settings, JsonObject input, CancellationToken token)
    {
        var prepared=PrepareRequest(input,settings.HasFeishuSecret);
        var request=prepared.Request;var action=prepared.Action;var supplied=prepared.Supplied;
        string? secret = supplied;
        if (action is "v2-feishu-test" or "v2-feishu-sync" or "v2-feishu-row" or "v2-feishu-submit")
        {
            secret ??= settings.GetFeishuSecret();
            if (string.IsNullOrWhiteSpace(secret)) throw new InvalidOperationException("请先在设置中填写飞书 App Secret。");
            request["app_secret"] = secret;
        }
        var root=ReferenceMedia.Workspace();
        var code=root is null ? Path.Combine(AppContext.BaseDirectory,"Resources","Brand") : Path.Combine(root,"矩阵制片","content");
        var python=ContentBridge.ResolvePython(root);
        var info=new ProcessStartInfo(python) { WorkingDirectory=root ?? AppContext.BaseDirectory, UseShellExecute=false,
            CreateNoWindow=true, RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true,
            StandardInputEncoding=new UTF8Encoding(false), StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8 };
        foreach (var arg in new[]{"-B","-X","utf8",Path.Combine(code,"studio.py")}) info.ArgumentList.Add(arg);
        info.Environment["PYTHONIOENCODING"]="utf-8";
        AppSettings.ConfigureWorkstationEnvironment(info.Environment);
        info.Environment["MIXCUT_CONTENT_NATIVE_DB"]=AppPaths.DatabaseFile;
        if (root is null && !info.Environment.ContainsKey("MIXCUT_CONTENT_DATA")) info.Environment["MIXCUT_CONTENT_DATA"]=Path.Combine(AppPaths.Root,"内容生产数据");
        using var process=Process.Start(info) ?? throw new InvalidOperationException("飞书内容服务启动失败。");
        using var cancel=token.Register(()=> { try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) {} });
        var stderr=process.StandardError.ReadToEndAsync();
        await process.StandardInput.WriteLineAsync(request.ToJsonString());
        process.StandardInput.Close();
        JsonObject? result=null;string? error=null;
        while (await process.StandardOutput.ReadLineAsync(token) is { } line)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            JsonObject? message;
            try { message=JsonNode.Parse(line)?.AsObject(); }
            catch (System.Text.Json.JsonException) { throw new InvalidOperationException("飞书服务返回格式无效。"); }
            if (message?["result"] is JsonObject value) result=value;
            if (message?["error"] is { } problem) error=problem.ToString();
        }
        await process.WaitForExitAsync(token); await stderr; token.ThrowIfCancellationRequested();
        if (error is not null) error=RedactDiagnostic(error,secret);
        if (error is not null || result is null || process.ExitCode!=0)
            throw new InvalidOperationException(error ?? "飞书服务未完成，请检查配置与网络。");
        if (!string.IsNullOrEmpty(secret) && ContainsSecret(result,secret))
            throw new InvalidOperationException("飞书服务返回了敏感数据，已阻止显示。");
        CommitSecretAfterSave(prepared,result,settings.SaveFeishuSecret,settings.RemoveFeishuSecret);
        return result;
    }
}
