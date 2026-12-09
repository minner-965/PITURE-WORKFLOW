using System.IO;
using System.Text.Json.Nodes;
using MixCut.Services.Content;
using Xunit;
namespace MixCut.Tests.Services.Content;
public sealed class FeishuNoticeTrackerTests
{
 [Fact]
 public void AuthEventNotRepeatedAcrossPollOrRestartButNewEventNotifies()
 {
  var path=Path.Combine(Path.GetTempPath(),"feishu-notice-"+Guid.NewGuid().ToString("N")+".json");
  try
  {
   var item=new JsonObject { ["kind"]="auth",["message"]="请重新授权",["at"]="one" };
   var tracker=new FeishuNoticeTracker();Assert.Single(tracker.Observe(new JsonArray(item.DeepClone())));
   Assert.Empty(tracker.Observe(new JsonArray(item.DeepClone())));tracker.Save(path);
   var restored=FeishuNoticeTracker.Load(path);Assert.Empty(restored.Observe(new JsonArray(item.DeepClone())));
   Assert.Empty(restored.Observe(new JsonArray()));
   item["at"]="two";Assert.Single(restored.Observe(new JsonArray(item.DeepClone())));
  }
  finally { if(File.Exists(path))File.Delete(path); }
 }
}
