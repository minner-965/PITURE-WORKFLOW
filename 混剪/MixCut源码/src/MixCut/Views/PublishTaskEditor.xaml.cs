using System.Globalization;
using System.Windows;
using MixCut.Services.Publishing;
namespace MixCut.Views;

public partial class PublishTaskEditor : Window
{
    private readonly PublishTask _task;
    private readonly PublishQueue _queue;
    public PublishTaskEditor(PublishQueue queue, PublishTask task, IEnumerable<PublishAccount> accounts)
    {
        InitializeComponent(); _queue = queue; _task = task;
        Account.ItemsSource = accounts.Where(a => a.Platform == task.Platform && !a.Paused && a.LoginStatus == "ok").ToList();
        Account.SelectedValue = task.AccountId; if (Account.SelectedIndex < 0) Account.SelectedIndex = 0;
        var when = task.ScheduledAt ?? DateTime.Today.AddDays(1).AddHours(9);
        Day.SelectedDate = when.Date; At.Text = when.ToString("HH:mm"); Headline.Text = task.Title;
        Description.Text = task.Description; Tags.Text = task.Tags;
        DirectConnection.Visibility = task.Platform == "douyin" ? Visibility.Visible : Visibility.Collapsed;
        DirectConnection.IsChecked = task.DirectConnection;
        IsTest.IsChecked = task.IsTest;
        RequirePublic.IsChecked = task.RequirePublic;
        RequirePublic.Visibility = task.Platform == "douyin" ? Visibility.Visible : Visibility.Collapsed;
    }
    private async void Save(object sender, RoutedEventArgs e)
    {
        if (Account.SelectedValue is not Guid id || Day.SelectedDate is not DateTime day ||
            !TimeOnly.TryParseExact(At.Text.Trim(), "HH:mm", CultureInfo.InvariantCulture, DateTimeStyles.None, out var time))
        { Error.Text = "请选择可用账号、日期和时间，例如 09:30。"; return; }
        IsEnabled = false;
        try
        {
            await _queue.EditAsync(_task.Id, id, day.Date + time.ToTimeSpan(), Headline.Text, Description.Text,
                Tags.Text.Replace('，', ','), DateTime.Now, DirectConnection.IsChecked == true, IsTest.IsChecked == true, RequirePublic.IsChecked == true);
            DialogResult = true;
        }
        catch (Exception ex) { Error.Text = ex.GetBaseException().Message; }
        finally { IsEnabled = true; }
    }
}
