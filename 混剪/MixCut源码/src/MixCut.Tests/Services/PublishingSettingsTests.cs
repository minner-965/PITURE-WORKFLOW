using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using MixCut.Services.Publishing;
using MixCut.Views;
using Xunit;

namespace MixCut.Tests.Services;

public class PublishingSettingsTests
{
    [Theory]
    [InlineData("Start-Sleep -Seconds 30", "未响应")]
    [InlineData("Start-Sleep -Milliseconds 350; exit 9", "异常退出")]
    public async Task SettingsRemainsResponsiveAndAllowsRetry(string operation, string expected)
    {
        var temp = Directory.CreateTempSubdirectory("mixcut-settings-");
        string script = Path.Combine(temp.FullName, "setup.ps1");
        File.WriteAllText(script, "param([string] $Root)\n" + operation);
        var completion = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var thread = new Thread(() =>
        {
            try
            {
                SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
                var view = new PublishingComponentsView
                {
                    Service = new SidecarService(temp.FullName, temp.FullName, TimeSpan.FromSeconds(2))
                };
                var install = (Button)view.FindName("InstallButton");
                var summary = (TextBlock)view.FindName("Summary");
                install.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                Assert.False(install.IsEnabled);
                int ticks = 0;
                var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
                timer.Tick += (_, _) => ticks++;
                timer.Start();
                var elapsed = Stopwatch.StartNew();
                while (!install.IsEnabled && elapsed.Elapsed < TimeSpan.FromSeconds(8))
                {
                    var frame = new DispatcherFrame();
                    Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background,
                        new Action(() => frame.Continue = false));
                    Dispatcher.PushFrame(frame);
                    Thread.Sleep(8);
                }
                timer.Stop();
                Assert.True(ticks > 0, "The WPF dispatcher did not run");
                Assert.True(install.IsEnabled);
                Assert.Contains(expected, summary.Text);
                completion.SetResult();
            }
            catch (Exception ex) { completion.SetException(ex); }
            finally { Dispatcher.CurrentDispatcher.InvokeShutdown(); }
        }) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        try { await completion.Task.WaitAsync(TimeSpan.FromSeconds(12)); }
        finally
        {
            File.Delete(script);
            temp.Delete();
        }
    }
    [Fact]
    public async Task AccountEditorShowsBothContentTypesAndUnlimitedInheritance()
    {
        await using var fixture=new PublishingFixture(); await fixture.Initialize();
        var done=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var thread=new Thread(() =>
        {
            try
            {
                var editor=new AccountEditorWindow(fixture.Accounts,new PublishAccount { Platform="douyin", Name="测试账号" });
                var choices=(WrapPanel)editor.FindName("ContentTypeOptions");
                Assert.Equal(2,choices.Children.OfType<CheckBox>().Count(x=>x.IsChecked==true));
                Assert.Equal("1",((TextBox)editor.FindName("FactoryRatio")).Text);
                Assert.Equal("1",((TextBox)editor.FindName("ArticleRatio")).Text);
                Assert.Equal("",((TextBox)editor.FindName("Quota")).Text);
                Assert.Equal("",((TextBox)editor.FindName("GapOverride")).Text);
                Assert.False(((CheckBox)editor.FindName("OverrideWindows")).IsChecked);
                editor.Close();done.SetResult();
            }
            catch (Exception e) { done.SetException(e); }
            finally { Dispatcher.CurrentDispatcher.InvokeShutdown(); }
        }) { IsBackground=true };
        thread.SetApartmentState(ApartmentState.STA);thread.Start();
        await done.Task.WaitAsync(TimeSpan.FromSeconds(10));
    }
}
