using System.Windows;
using System.Windows.Controls;
using MixCut.Services.Publishing;
namespace MixCut.Views;

public partial class AccountEditorWindow : Window
{
    private readonly AccountService _accounts;
    private readonly Guid _id;
    public AccountEditorWindow(AccountService accounts, PublishAccount row)
    {
        InitializeComponent();
        _accounts = accounts;
        _id = row.Id;
        Platform.ItemsSource = PublishPlatforms.Names;
        Platform.SelectedValue = row?.Platform ?? "douyin";
        Platform.IsEnabled = false;
        Title = "编辑账号";
        AccountName.Text = row?.Name ?? ""; Group.Text = row?.Group ?? "";
        Stage.SelectedIndex = row?.Stage == "mature" ? 1 : 0;
        Quota.Text = row?.DailyLimitOverride?.ToString() ?? "";
        GapOverride.Text = row?.GapMinutesOverride?.ToString() ?? "";
        OverrideWindows.IsChecked = row?.WindowsOverride != null; WindowsOverride.Text = row?.WindowsOverride ?? "";
        FactoryRatio.Text = (row?.FactoryRatio ?? 1).ToString(); ArticleRatio.Text = (row?.ArticleRatio ?? 1).ToString();
        var selected = (row?.ContentTypes ?? "factory,article").Split(',');
        foreach (var type in PublishContentTypes.Names)
            ContentTypeOptions.Children.Add(new CheckBox { Content=type.Value, Tag=type.Key, IsChecked=selected.Contains(type.Key), Margin=new Thickness(0,0,12,0) });
        Notes.Text = row?.Note ?? ""; Paused.IsChecked = row?.Paused ?? false;
    }
    private async void Save(object sender, RoutedEventArgs e)
    {
        int? quota = null;
        if (!string.IsNullOrWhiteSpace(Quota.Text))
        {
            if (!int.TryParse(Quota.Text, out int n) || n < 0) { Error.Text = "每日上限不能为负。"; return; }
            quota = n;
        }
        int? gap = null;
        if (!string.IsNullOrWhiteSpace(GapOverride.Text))
        {
            if (!int.TryParse(GapOverride.Text, out int g) || g < 0) { Error.Text = "间隔不能为负。"; return; }
            gap = g;
        }
        if (!int.TryParse(FactoryRatio.Text, out int factoryRatio) || factoryRatio < 1 ||
            !int.TryParse(ArticleRatio.Text, out int articleRatio) || articleRatio < 1) { Error.Text = "比例须为正整数。"; return; }
        var contentTypes=string.Join(',',ContentTypeOptions.Children.OfType<CheckBox>().Where(x=>x.IsChecked==true).Select(x=>(string)x.Tag));
        if (contentTypes.Length == 0) { Error.Text = "请选择发布内容。"; return; }
        IsEnabled = false;
        try
        {
            await _accounts.SaveAsync(new PublishAccount
            {
                Id = _id,
                Platform = (string)Platform.SelectedValue,
                Name = AccountName.Text,
                Group = Group.Text,
                Stage = Stage.SelectedIndex == 0 ? "new" : "mature",
                DailyLimitOverride = quota, GapMinutesOverride = gap,
                WindowsOverride = OverrideWindows.IsChecked == true ? WindowsOverride.Text.Trim() : null,
                ContentTypes = contentTypes, FactoryRatio = factoryRatio, ArticleRatio = articleRatio,
                Paused = Paused.IsChecked == true,
                Note = Notes.Text
            }, requireExisting: true);
            DialogResult = true;
        }
        catch (Exception ex) { Error.Text = ex.GetBaseException().Message; }
        finally { IsEnabled = true; }
    }
}
