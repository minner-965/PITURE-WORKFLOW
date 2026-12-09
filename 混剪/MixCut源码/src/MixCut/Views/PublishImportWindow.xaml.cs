using System.Windows;
using Microsoft.Win32;
using MixCut.Services.Publishing;
namespace MixCut.Views;

public partial class PublishImportWindow : Window
{
    private readonly PublishQueue _queue;
    public string ImportResult { get; private set; } = "";
    public PublishImportWindow(PublishQueue queue)
    {
        InitializeComponent(); _queue = queue;
        try
        {
            var batches = PublishSources.Delivered(); Batches.ItemsSource = batches; Batches.SelectedIndex = batches.Count > 0 ? 0 : -1;
            BatchMode.IsEnabled = batches.Count > 0; if (batches.Count == 0) Batches.ToolTip = "尚无已交付的生产批次。";
        }
        catch (Exception ex) { BatchMode.IsEnabled = false; Result.Text = ex.GetBaseException().Message; }
    }
    private void Browse(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "选择成片文件夹" };
        if (dlg.ShowDialog(this) == true) { Folder.Text = dlg.FolderName; FolderMode.IsChecked = true; }
    }
    private void BrowseFile(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog { Title = "选择一条成片", Filter = "MP4 成片 (*.mp4)|*.mp4" };
        if (dlg.ShowDialog(this) == true) { Folder.Text = dlg.FileName; FolderMode.IsChecked = true; }
    }
    private async void Import(object sender, RoutedEventArgs e)
    {
        IsEnabled = false;
        try
        {
            var platforms = new List<string>();
            if (Douyin.IsChecked == true) platforms.Add("douyin");
            if (Xhs.IsChecked == true) platforms.Add("xiaohongshu");
            if (Channels.IsChecked == true) platforms.Add("channels");
            var media = BatchMode.IsChecked == true && Batches.SelectedItem is DeliveredBatch batch ? batch.Films :
                PublishSources.FromPath(Folder.Text.Trim(), BatchName.Text);
            Result.Text = "正在校验成片并写入草稿…";
            var r = await _queue.ImportAsync(media, platforms, TitleTemplate.Text, Description.Text, Tags.Text.Replace('，', ','), isTest: IsTest.IsChecked == true);
            ImportResult = $"已导入 {r.Added} 个草稿，跳过 {r.Skipped} 个已有任务。";
            DialogResult = true;
        }
        catch (Exception ex) { Result.Text = ex.GetBaseException().Message; }
        finally { IsEnabled = true; }
    }
}
