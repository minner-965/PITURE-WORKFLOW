using System.Diagnostics;
using System.IO;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace MixCut.Views;

public partial class ContentProductionView
{
    private void MusicLibraryClick(object sender, RoutedEventArgs e)
        => new MusicLibraryWindow(_bridge) { Owner = Window.GetWindow(this) }.Show();
}

internal sealed class MusicLibraryWindow : Window
{
    private readonly MixCut.Services.Content.ContentBridge bridge;
    private readonly ListBox list = new() { Height = 220, Margin = new Thickness(3) };
    private readonly TextBox keyword = new() { Width = 220, Margin = new Thickness(3) };
    private readonly TextBox source = new() { Width = 380, Margin = new Thickness(3) };
    private readonly TextBox title = new() { Width = 180, Margin = new Thickness(3) };
    private readonly TextBox author = new() { Width = 180, Margin = new Thickness(3) };
    private readonly TextBox url = new() { Width = 380, Margin = new Thickness(3) };
    private readonly TextBox reason = new() { Width = 200, Margin = new Thickness(3), Text = "平台版权或静音" };
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(3) };
    private static string Value(JsonNode? node, string key) => node?[key]?.ToString() ?? "";
    private JsonObject? Selected => (list.SelectedItem as ListBoxItem)?.Tag as JsonObject;

    internal MusicLibraryWindow(MixCut.Services.Content.ContentBridge bridge)
    {
        this.bridge = bridge; Title = "配乐管理"; Width = 760; Height = 700;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        var panel = new StackPanel { Margin = new Thickness(14) };
        Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        panel.Children.Add(Row("搜索配乐", keyword, Button("搜索", async () => await Search()), Button("刷新曲库", async () => await Refresh())));
        panel.Children.Add(list);
        panel.Children.Add(Row("", Button("试听选中", Preview), Button("听过，批准入轮换", async () => await Approve()), reason, Button("撤回并查看成片", async () => await Withdraw())));
        panel.Children.Add(new TextBlock { Text = "选择搜索结果可填入音乐信息，也可导入本地音轨或音乐直链。" });
        panel.Children.Add(Row("音轨路径或直链", source, Button("选择文件", Choose)));
        panel.Children.Add(Row("曲名", title)); panel.Children.Add(Row("作者", author)); panel.Children.Add(Row("来源链接", url));
        panel.Children.Add(Button("导入并筛查", async () => await Import())); panel.Children.Add(status);
        list.SelectionChanged += (_, _) => FillSelection();
        Loaded += async (_, _) => await Refresh();
    }
    private static WrapPanel Row(string caption, params UIElement[] controls)
    {
        var row = new WrapPanel(); row.Children.Add(new TextBlock { Text = caption, Width = 115, VerticalAlignment = VerticalAlignment.Center });
        foreach (var control in controls) row.Children.Add(control); return row;
    }
    private static Button Button(string label, Action action)
    {
        var button = new Button { Content = label, Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(3) };
        button.Click += (_, _) => action(); return button;
    }
    private async Task<JsonObject?> Call(JsonObject request)
    {
        try { status.Text = "处理中，请稍候…"; var result = await bridge.RunAsync(request, s => status.Text = s, CancellationToken.None); status.Text = "完成"; return result; }
        catch (Exception ex) { status.Text = ex.Message; return null; }
    }
    private async Task Refresh()
    {
        var result = await Call(new JsonObject { ["action"] = "v2-music-list" }); if (result == null) return;
        list.Items.Clear();
        foreach (var group in new[] { "candidates", "tracks" })
            if (result[group] is JsonArray rows) foreach (var row in rows.OfType<JsonObject>())
                list.Items.Add(new ListBoxItem { Content = $"{Value(row,"status")}　{Value(row,"title")} {Value(row,"track")}　{Value(row,"author")}", Tag = row.DeepClone() });
    }
    private async Task Search()
    {
        var result = await Call(new JsonObject { ["action"] = "v2-music-search", ["keyword"] = keyword.Text }); if (result == null) return;
        list.Items.Clear(); if (result["items"] is JsonArray rows) foreach (var row in rows.OfType<JsonObject>())
            list.Items.Add(new ListBoxItem { Content = $"搜索结果　{Value(row,"music_title")}　{Value(row,"music_author")}", Tag = row.DeepClone() });
        if (list.Items.Count == 0) status.Text = "没有可用的独立音乐结果";
    }
    private void FillSelection()
    {
        var row = Selected; if (row == null || string.IsNullOrEmpty(Value(row, "music_title"))) return;
        title.Text = Value(row,"music_title"); author.Text = Value(row,"music_author"); source.Text = Value(row,"music_url");
        url.Text = "https://www.douyin.com/video/" + Value(row,"id");
    }
    private void Choose() { var dialog = new OpenFileDialog { Filter = "音频文件|*.wav;*.mp3;*.m4a;*.aac;*.flac|所有文件|*.*" }; if (dialog.ShowDialog() == true) source.Text = dialog.FileName; }
    private void Preview()
    {
        var path = Value(Selected,"preview_path"); if (path.Length == 0) path = Value(Selected,"path");
        if (!File.Exists(path)) { status.Text = "请选择可试听的曲目"; return; }
        try { Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); } catch (Exception ex) { status.Text = ex.Message; }
    }
    private async Task Import()
    {
        var result = await Call(new JsonObject { ["action"]="v2-music-import", ["source"]=source.Text, ["title"]=title.Text, ["author"]=author.Text, ["source_url"]=url.Text });
        if (result != null) await Refresh();
    }
    private async Task Approve()
    {
        var sha = Value(Selected,"sha256"); if (sha.Length == 0) { status.Text = "请选择待听审曲目"; return; }
        if (await Call(new JsonObject { ["action"]="v2-music-approve", ["sha256"]=sha }) != null) await Refresh();
    }
    private async Task Withdraw()
    {
        var track = Value(Selected,"track"); if (track.Length == 0) track = Value(Selected,"path");
        if (track.Length == 0) { status.Text = "请选择已入轮换曲目"; return; }
        var result = await Call(new JsonObject { ["action"]="v2-music-withdraw", ["track"]=track, ["reason"]=reason.Text });
        if (result != null) status.Text = "已撤回。受影响成片：\n" + string.Join("\n", (result["films"] as JsonArray)?.Select(x => x?.ToString()) ?? []);
    }
}
