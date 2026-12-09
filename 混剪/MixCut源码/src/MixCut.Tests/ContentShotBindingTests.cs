using System.Text.Json.Nodes;
using MixCut.Views;
using Xunit;

namespace MixCut.Tests;

public class ContentShotBindingTests
{
    [Theory]
    [InlineData("{}")]
    [InlineData("""{"file":"d:/clips/仓库.mp4","source_start":0,"fit":"contain"}""")]
    [InlineData("""{"file":"d:/clips/物流.mp4","source_start":0,"label":"物流情景示意"}""")]
    [InlineData("""{"segments":[{"file":"d:/clips/备料.mp4","source_start":0.4,"weight":2.3},{"file":"d:/clips/混料.mp4","source_start":2,"crop":[16,20,400,600],"fit":"contain","weight":6.7}]}""")]
    public void ExistingBindingSurvivesEditingAnotherField(string json)
    {
        var binding = JsonNode.Parse(json)!;
        var displayed = ContentProductionView.V2FileLine(binding);
        var recovered = ContentProductionView.ParseV2FileLine(displayed);
        Assert.True(JsonNode.DeepEquals(binding, recovered));
    }
}
