using System.Text.Json.Nodes;
using MixCut.Services.Content;
using Xunit;
namespace MixCut.Tests.Services.Content;
public sealed class FeishuReviewStateTests
{
    [Fact]
    public void OnlyPendingRowsCanBeSentAndBadgeShowsRemoteState()
    {
        Assert.True(FeishuReviewState.IsPending(new JsonObject { ["status"]="待审批" }));
        Assert.False(FeishuReviewState.IsPending(new JsonObject { ["status"]="已通过" }));
        Assert.False(FeishuReviewState.IsPending(null));
        Assert.Equal("未送飞书",FeishuReviewState.Badge(new JsonObject()));
        Assert.Equal("冲突 双方均有修改",FeishuReviewState.Badge(new JsonObject { ["feishu_status"]="冲突",["feishu_message"]="双方均有修改" }));
    }
    [Fact]
    public void ConflictListExposesOnlyIdentifiedRows()
    {
        var value=new JsonObject { ["conflicts"]=new JsonArray(new JsonObject { ["ref_id"]="r1",["variant_id"]="v1",["message"]="需要选择" },new JsonObject { ["ref_id"]="r2",["message"]="无稿件" }) };
        var row=Assert.Single(FeishuReviewState.Conflicts(value));
        Assert.Equal("r1",row.RefId);Assert.Equal("v1",row.VariantId);Assert.Contains("需要选择",row.Label);
    }
    [Fact]
    public void PendingSelectionFindsAcrossSourcesWithoutApprovedOrFixed()
    {
        var sources=JsonNode.Parse("""[{"id":"a","kind":"spoken","title":"素材一","variants":[{"id":"v1","status":"待审批"},{"id":"v2","status":"已通过"}]},{"id":"b","kind":"spoken","title":"素材二","variants":[{"id":"v3","status":"待审批"}]},{"id":"c","kind":"fixed","variants":[{"id":"v4","status":"待审批"}]}]""")!.AsArray();
        var pending=FeishuReviewState.Pending(sources);
        Assert.Equal(2,pending.Count);Assert.Equal(new[]{"v1","v3"},pending.Select(x=>x.VariantId));
    }
    [Fact]
    public void ConflictLabelShowsBothVersions()
    {
        var value=JsonNode.Parse("""{"conflicts":[{"ref_id":"r","variant_id":"v","message":"冲突","local_title":"本地标题","local_body":"本地正文","remote_title":"远端标题","remote_body":"远端正文"}]}""")!.AsObject();
        var label=Assert.Single(FeishuReviewState.Conflicts(value)).Label;
        Assert.Contains("本地正文",label);Assert.Contains("远端正文",label);
    }
}
