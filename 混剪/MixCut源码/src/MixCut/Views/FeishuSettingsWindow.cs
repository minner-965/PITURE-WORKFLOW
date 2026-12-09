using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using MixCut.Services.Content;
using MixCut.Utilities;

namespace MixCut.Views;

internal sealed class FeishuSettingsWindow : Window
{
    private readonly AppSettings _settings;
    private readonly TextBox _appId=new(), _url=new(), _reviewers=new() { AcceptsReturn=true, Height=70, TextWrapping=TextWrapping.Wrap };
    private readonly PasswordBox _secret=new();
    private readonly CheckBox _colleague = new() { Content = "同事模式（只制作自己的已通过工厂口播）" };
    private readonly TextBox _submitter = new(), _submitterId = new(), _claimDirectory = new();
    private readonly CheckBox _enabled=new() { Content="启用飞书审核同步（默认关闭）" }, _clear=new() { Content="清除已保存密钥" };
    private readonly TextBlock _status=new() { TextWrapping=TextWrapping.Wrap, Margin=new Thickness(0,12,0,0) };
    private readonly Button _save=new() { Content="保存", Padding=new Thickness(16,6,16,6), Margin=new Thickness(0,0,8,0) }, _test=new() { Content="测试连接", Padding=new Thickness(16,6,16,6) };
    public FeishuSettingsWindow(AppSettings settings)
    {
        _settings=settings;Title="工厂口播 · 飞书审核设置";Width=560;Height=710;WindowStartupLocation=WindowStartupLocation.CenterOwner;
        var panel=new StackPanel { Margin=new Thickness(20) };
        void Field(string label,UIElement control) { panel.Children.Add(new TextBlock { Text=label,Margin=new Thickness(0,9,0,4) });panel.Children.Add(control); }
        _colleague.IsChecked = AppSettings.IsColleague;
        panel.Children.Add(_colleague);
        Field("投稿人（填写飞书姓名）", _submitter);
        Field("投稿人 Open ID（飞书同名时填写）", _submitterId);
        Field("跨电脑认领目录（各机填写相同的 Windows 网络共享路径）", _claimDirectory);
        panel.Children.Add(_enabled);Field("App ID",_appId);Field("App Secret（保存到 Windows 凭据管理器）",_secret);
        panel.Children.Add(_clear);Field("多维表格链接",_url);Field("审核人 Open ID 白名单（同事送审必填，每行一个）",_reviewers);
        var buttons=new StackPanel { Orientation=Orientation.Horizontal,Margin=new Thickness(0,14,0,0) };buttons.Children.Add(_save);buttons.Children.Add(_test);panel.Children.Add(buttons);panel.Children.Add(_status);
        Content=new ScrollViewer { Content=panel,VerticalScrollBarVisibility=ScrollBarVisibility.Auto };
        Loaded+=async (_,_)=>await LoadConfig();_save.Click+=async (_,_)=>await Submit("v2-feishu-save");_test.Click+=async (_,_)=>await Submit("v2-feishu-test");
    }
    private async Task LoadConfig()
    {
        try
        {
            var result=await FeishuNativeBridge.RunAsync(_settings,new JsonObject { ["action"]="v2-feishu-settings" },CancellationToken.None);
            var cfg=result["settings"] as JsonObject ?? new();
            _enabled.IsChecked=cfg["enabled"]?.GetValue<bool>()==true;_appId.Text=cfg["app_id"]?.ToString()??"";_url.Text=cfg["table_url"]?.ToString()??"";
            _submitter.Text=cfg["submitter_name"]?.ToString()??"";
            _submitterId.Text=cfg["submitter_id"]?.ToString()??"";
            _claimDirectory.Text=cfg["feishu_claim_directory"]?.ToString()??"";
            _reviewers.Text=string.Join(Environment.NewLine,(cfg["reviewer_ids"] as JsonArray ?? new()).Select(x=>x?.ToString()).Where(x=>!string.IsNullOrWhiteSpace(x)));
            _status.Text=_settings.HasFeishuSecret ? "已保存密钥；输入新密钥可替换。" : "尚未保存密钥。";
        }
        catch(Exception) { _status.Text="无法读取飞书设置，请检查服务是否已安装。"; }
    }
    private async Task Submit(string action)
    {
        _save.IsEnabled=_test.IsEnabled=false;
        try
        {
            var ids=new JsonArray();foreach(var item in _reviewers.Text.Split(['\r','\n',',','，'],StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries))ids.Add(item);
            var req=new JsonObject { ["action"]=action,["app_id"]=_appId.Text.Trim(),["table_url"]=_url.Text.Trim(),["reviewer_ids"]=ids,["enabled"]=_enabled.IsChecked==true,["submitter_name"]=_submitter.Text.Trim(),["submitter_id"]=_submitterId.Text.Trim(),["feishu_claim_directory"]=_claimDirectory.Text.Trim() };
            if (!string.IsNullOrWhiteSpace(_secret.Password)) req["app_secret"]=_secret.Password;
            if (action=="v2-feishu-save" && _clear.IsChecked==true) req["clear_secret"]=true;
            if (action == "v2-feishu-save" && _colleague.IsChecked == true && _enabled.IsChecked == true)
            {
                if (string.IsNullOrWhiteSpace(_submitter.Text))
                    throw new InvalidOperationException("请填写投稿人的飞书姓名。");
                var probe = (JsonObject)req.DeepClone();
                probe["action"] = "v2-feishu-test";
                probe.Remove("clear_secret");
                var checkedConnection = await FeishuNativeBridge.RunAsync(_settings, probe, CancellationToken.None);
                var verifiedId = checkedConnection["submitter"]?["open_id"]?.ToString();
                if (string.IsNullOrWhiteSpace(verifiedId))
                    throw new InvalidOperationException(checkedConnection["message"]?.ToString() ?? "无法核对飞书投稿人。");
                req["submitter_id"] = verifiedId;
                _submitterId.Text = verifiedId;
            }
            var result=await FeishuNativeBridge.RunAsync(_settings,req,CancellationToken.None);
            _status.Text=result["message"]?.ToString()??"操作完成。";
            if(result["submitter"]?["open_id"] is JsonValue id) _submitterId.Text=id.ToString();
            if(action=="v2-feishu-save" && result["ok"]?.GetValue<bool>() != false)
            {
                var colleague = _colleague.IsChecked == true;
                if (colleague != AppSettings.IsColleague)
                {
                    _settings.SetColleague(colleague);
                    _status.Text += " 请重启 MixCut 以刷新导航和后台服务。";
                }
                _secret.Clear();_clear.IsChecked=false;
            }
        }
        catch(Exception ex) { _status.Text=ex.Message; }
        finally { _save.IsEnabled=_test.IsEnabled=true; }
    }
}
