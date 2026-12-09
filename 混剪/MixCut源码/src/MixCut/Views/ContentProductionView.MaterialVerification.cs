using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Threading;

namespace MixCut.Views;

public partial class ContentProductionView
{
    private DispatcherTimer? _materialVerificationTimer;
    private bool _checkingMaterialVerification;
    private bool _materialBatchRunning;

    private void InitializeMaterialVerification()
    {
        _materialVerificationTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(12) };
        _materialVerificationTimer.Tick += (_, _) => RefreshMaterialVerification();
        Loaded += (_, _) => { _materialVerificationTimer.Start(); RefreshMaterialVerification(); };
        Unloaded += (_, _) => _materialVerificationTimer.Stop();
    }

    private async void RefreshMaterialVerification()
    {
        if (_checkingMaterialVerification) return;
        _checkingMaterialVerification = true;
        try
        {
            var state = await _bridge.RunAsync(new JsonObject { ["action"] = "v2-material-alerts" }, _ => { }, CancellationToken.None);
            var pending = state["pending"] as JsonArray;
            MaterialVerifyButton.Visibility = pending?.OfType<JsonObject>().Any(x => x["platform"]?.ToString() == "抖音") == true
                ? Visibility.Visible : Visibility.Collapsed;
        }
        catch (Exception ex) { Serilog.Log.Warning(ex, "无法读取素材验证状态"); }
        finally { _checkingMaterialVerification = false; }
    }

    private async void MaterialVerifyClick(object sender, RoutedEventArgs e)
    {
        try { await _bridge.RunAsync(new JsonObject { ["action"] = "v2-material-verify", ["platform"] = "抖音" }, _ => { }, CancellationToken.None); }
        catch (Exception ex) { Components.ToastService.Show(ex.Message); }
    }

    private void MaterialDocumentClick(object sender, RoutedEventArgs e) => RunMaterialBatch(true);
    private void MaterialInputClick(object sender, RoutedEventArgs e) => RunMaterialBatch(false);

    private async void RunMaterialBatch(bool document)
    {
        if (_materialBatchRunning) return;
        _materialBatchRunning = true;
        try
        {
            var request = new JsonObject { ["action"] = "v2-material-batch", ["keyword_document"] = document };
            if (!document)
            {
                var words = Regex.Split(MaterialKeywords.Text, @"[\s,，、]+").Where(word => word.Length > 0);
                request["keywords"] = new JsonArray(words.Select(word => (JsonNode?)JsonValue.Create(word)).ToArray());
                request["links"] = MaterialLinks.Text;
            }
            Status.Text = "正在补素材";
            var result = await _bridge.RunAsync(request, text => Dispatcher.InvokeAsync(() => Status.Text = text),
                CancellationToken.None);
            Status.Text = result["verification_required"]?.GetValue<bool>() == true ? "抖音要验证，已记录补素材进度。"
                : result["error"]?.ToString() ?? $"补素材批次完成。记录 {result["checkpoint"]}";
            RefreshMaterialVerification();
        }
        catch (Exception ex) { Status.Text = ex.Message; }
        finally { _materialBatchRunning = false; }
    }
}
