using System.Text.Json;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services.Publishing;
public sealed class SingleAccountScanTests
{
    private static PublishingReply Success(Guid id, bool existing) => new(true,
        JsonSerializer.SerializeToElement(new { account_id=id, account_name="测试账号", redirected=existing, logged_in=true }), "");

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task SuccessOrExistingScansOnceAndKeepsResolvedAccount(bool existing)
    {
        int created=0, scanned=0, removed=0; Guid selected=Guid.NewGuid();
        var result=await SingleAccountScan.RunAsync("douyin", a=>{created++;return Task.CompletedTask;},
            (id,ct)=>{scanned++;return Task.FromResult<PublishingReply?>(Success(selected,existing));},
            id=>{removed++;return Task.CompletedTask;},CancellationToken.None);
        Assert.Equal(1,created);Assert.Equal(1,scanned);Assert.Equal(0,removed);
        Assert.Equal(selected,result.AccountId);
        Assert.Contains(existing ? "已存在" : "已添加",result.Message);
    }

    [Theory]
    [InlineData("cancel")]
    [InlineData("failure")]
    [InlineData("timeout")]
    public async Task UnsuccessfulScanCleansOnlyTemporaryAccount(string outcome)
    {
        Guid temporary=Guid.Empty, removed=Guid.Empty;int calls=0;
        var result=await SingleAccountScan.RunAsync("douyin",a=>{temporary=a.Id;return Task.CompletedTask;},
            (id,ct)=> {calls++; if(outcome=="cancel") throw new OperationCanceledException();
                if(outcome=="timeout") throw new TimeoutException("超时");
                return Task.FromResult<PublishingReply?>(new PublishingReply(false,default,"失败"));},
            id=>{removed=id;return Task.CompletedTask;},CancellationToken.None);
        Assert.Equal(1,calls);Assert.Equal(temporary,removed);Assert.Null(result.AccountId);
        Assert.Contains(outcome=="cancel" ? "取消" : "未完成",result.Message);
    }
}
