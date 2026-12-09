using System.Text.Json.Nodes;
using MixCut.Services.Content;
using Xunit;
namespace MixCut.Tests.Services.Content;
public sealed class FeishuNativeBridgeTests
{
 [Fact]
 public void SaveSendsOnlyPresenceNotSecret()
 {
  var input=new JsonObject { ["action"]="v2-feishu-save",["app_id"]="app",["app_secret"]="fake-secret" };
  var p=FeishuNativeBridge.PrepareRequest(input,false);
  Assert.True(p.Request["has_secret"]!.GetValue<bool>());Assert.Null(p.Request["app_secret"]);
  Assert.DoesNotContain("fake-secret",p.Request.ToJsonString());Assert.Equal("fake-secret",p.Supplied);
 }
 [Fact]
 public void ClearOverridesExistingPresenceAndDisallowsDoubleIntent()
 {
  var p=FeishuNativeBridge.PrepareRequest(new JsonObject { ["action"]="v2-feishu-save",["clear_secret"]=true },true);
  Assert.False(p.Request["has_secret"]!.GetValue<bool>());Assert.Null(p.Request["clear_secret"]);
  Assert.Throws<ArgumentException>(()=>FeishuNativeBridge.PrepareRequest(new JsonObject { ["action"]="v2-feishu-save",["clear_secret"]=true,["app_secret"]="fake" },true));
 }
 [Fact]
 public void UnexpectedActionsOrSecretOnPushAreRejected()
 {
  Assert.Throws<ArgumentException>(()=>FeishuNativeBridge.PrepareRequest(new JsonObject { ["action"]="other" },false));
  Assert.Throws<ArgumentException>(()=>FeishuNativeBridge.PrepareRequest(new JsonObject { ["action"]="v2-feishu-push",["app_secret"]="fake" },false));
 }
 [Fact]
 public void FailedConfigurationPreservesExistingSecret()
 {
  var prepared=FeishuNativeBridge.PrepareRequest(new JsonObject { ["action"]="v2-feishu-save",["app_secret"]="replacement" },true);
  string current="original";
  FeishuNativeBridge.CommitSecretAfterSave(prepared,new JsonObject { ["ok"]=false },x=>current=x,()=>current="");
  Assert.Equal("original",current);
  FeishuNativeBridge.CommitSecretAfterSave(prepared,new JsonObject { ["ok"]=true },x=>current=x,()=>current="");
  Assert.Equal("replacement",current);
 }
 [Fact]
 public void DiagnosticsPreserveTypeAndMeaningButRemoveSecrets()
 {
  var result=FeishuNativeBridge.RedactDiagnostic("ValueError: 回调失败 app_secret=fake-secret Authorization: Bearer access-123 cookie=session-77", "fake-secret");
  Assert.Contains("ValueError: 回调失败",result);
  Assert.DoesNotContain("fake-secret",result);Assert.DoesNotContain("access-123",result);Assert.DoesNotContain("session-77",result);
  Assert.True(FeishuNativeBridge.RedactDiagnostic(new string('x',2000),null).Length<=800);
 }
}
