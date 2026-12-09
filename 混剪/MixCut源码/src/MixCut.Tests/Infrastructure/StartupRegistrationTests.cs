using MixCut.Infrastructure;
using Xunit;

namespace MixCut.Tests.Infrastructure;

public sealed class StartupRegistrationTests
{
    private sealed class FakeStore : IStartupEntryStore
    {
        public string? Entry;
        public int Writes;
        public string? Read() => Entry;
        public void Write(string command) { Entry = command; Writes++; }
        public void Remove() { Entry = null; Writes++; }
    }

    [Fact]
    public void DefaultIsOffAndReadingNeverWrites()
    {
        var store = new FakeStore();
        Assert.False(new StartupRegistration(store).IsEnabled);
        Assert.Equal(0, store.Writes);
    }

    [Fact]
    public void OptInQuotesExecutableAndOptOutRemovesEntry()
    {
        var store = new FakeStore();
        var setting = new StartupRegistration(store);
        setting.SetEnabled(true, @"C:\Program Files\MixCut\MixCut.exe");
        Assert.True(setting.IsEnabled);
        Assert.Equal("\"C:\\Program Files\\MixCut\\MixCut.exe\" --start-minimized", store.Entry);
        setting.SetEnabled(false, "");
        Assert.False(setting.IsEnabled);
        Assert.Equal(2, store.Writes);
    }

    [Theory]
    [InlineData("")]
    [InlineData("MixCut.exe")]
    [InlineData(@"C:\Windows\System32\cmd.exe")]
    [InlineData("C:\\Bad\"Path\\MixCut.exe")]
    public void RefusesUnexpectedExecutable(string path)
    {
        var store = new FakeStore();
        Assert.Throws<InvalidOperationException>(() => new StartupRegistration(store).SetEnabled(true, path));
        Assert.Equal(0, store.Writes);
    }
}
