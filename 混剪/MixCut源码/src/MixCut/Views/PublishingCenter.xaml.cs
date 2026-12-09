using System.Windows.Controls;
using MixCut.Services.Publishing;
namespace MixCut.Views;

public partial class PublishingCenter : UserControl
{
    public PublishingCenter(AccountService accounts, PublishingWorker worker, PublishQueue queue, PublishInbox inbox)
    {
        _accounts = accounts; _worker = worker; _queue = queue; _inbox = inbox;
        InitializeComponent();
        AccountTab.Content = new PublishAccountsView(accounts, worker);
        First.SelectedDate = PreviewDay.SelectedDate = DateTime.Today;
        Last.SelectedDate = DateTime.Today.AddDays(6);
        StateFilter.ItemsSource = new[] { "全部状态", "草稿", "已确认", "发布中", "已发布", "失败", "已撤回" };
        StateFilter.SelectedIndex = 0;
    }
}
