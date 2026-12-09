using System.Text.Json;

namespace MixCut.Services.Publishing;

/// <summary>一次新增只创建一个临时账号并发起一次扫码。</summary>
public static class SingleAccountScan
{
    public sealed record Outcome(string Message, Guid? AccountId);
    public static async Task<Outcome> RunAsync(string platform,
        Func<PublishAccount,Task> create,
        Func<Guid,CancellationToken,Task<PublishingReply?>> scan,
        Func<Guid,Task> discardPending,
        CancellationToken token)
    {
        var temporary = new PublishAccount { Platform = platform, Name = "待扫码-" + Guid.NewGuid().ToString("N")[..8] };
        var created = false; var succeeded = false;
        try
        {
            token.ThrowIfCancellationRequested();
            created = true; await create(temporary);
            var reply = await scan(temporary.Id,token);
            if (reply is null) return new("已取消扫码。",null);
            if (!reply.Ok) return new("扫码未完成："+reply.Error,null);
            if (!Guid.TryParse(reply.Text("account_id"),out var id))
                throw new InvalidOperationException("扫码结果缺少账号标识，请刷新后核对。");
            var existing=reply.Data.ValueKind==JsonValueKind.Object && reply.Data.TryGetProperty("redirected",out var flag) && flag.ValueKind==JsonValueKind.True;
            var name=reply.Text("account_name") ?? "账号";
            succeeded=true;
            return new(existing ? $"账号「{name}」已存在，已更新登录状态。" : $"已添加并登录账号「{name}」。",id);
        }
        catch (OperationCanceledException) { return new("已取消扫码。",null); }
        catch (Exception ex) { return new("扫码未完成："+ex.GetBaseException().Message,null); }
        finally { if (created && !succeeded) await discardPending(temporary.Id); }
    }
}
