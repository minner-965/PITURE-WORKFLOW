using System.IO;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services;

public class SidecarServiceTests
{
    private static Task<SidecarReport> Run(string script, TimeSpan? limit = null,
        CancellationToken token = default, IProgress<string>? log = null)
    {
        var shell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
        return SidecarService.RunAsync(shell, ["-NoProfile", "-NonInteractive", "-Command", script],
            Path.GetTempPath(), limit ?? TimeSpan.FromSeconds(15), log, token);
    }

    [Fact]
    public async Task SendsDiagnosticsSeparatelyFromJson()
    {
        var diagnostics = new List<string>();
        var result = await Run("""
            [Console]::Error.WriteLine('loading'); [Console]::WriteLine('{"ok":true,"data":{},"error":""}'); exit 0
            """, log: new Collector(diagnostics));
        Assert.True(result.Ok);
        Assert.Equal(["loading"], diagnostics);
    }

    [Theory]
    [InlineData("exit 17")]
    [InlineData("Write-Output 'unstructured'; exit 0")]
    [InlineData("""Write-Output '{"ok":true,"data":{},"error":""}'; exit 2""")]
    [InlineData("""Write-Output 'extra stdout'; Write-Output '{"ok":true,"data":{},"error":""}'""")]
    public async Task AbnormalExitOrInvalidProtocolShowsRecoverableError(string script)
    {
        var result = await Run(script);
        Assert.False(result.Ok);
        Assert.Contains("异常退出", result.Error);
    }

    [Fact]
    public async Task BusinessErrorSurvivesTheBridge()
    {
        var result = await Run("""Write-Output '{"ok":false,"data":{},"error":"Needs repair"}'; exit 1""");
        Assert.False(result.Ok);
        Assert.Equal("Needs repair", result.Error);
    }

    [Fact]
    public async Task TimeoutReportsTheReason()
    {
        var result = await Run("Start-Sleep -Seconds 30", TimeSpan.FromSeconds(1));
        Assert.False(result.Ok);
        Assert.Contains("未响应", result.Error);
    }

    [Fact]
    public async Task UserCanCancelWhileTheComponentIsRunning()
    {
        using var cancel = new CancellationTokenSource(TimeSpan.FromSeconds(1));
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
            Run("Start-Sleep -Seconds 30", token: cancel.Token));
    }

    [Fact]
    public void IncompleteChecksDoNotProduceReadyStatus()
    {
        var partial = new SidecarReport(true, new() { { "python", new(true, "3.12", null) } }, "");
        Assert.False(SidecarService.CheckResults(partial).Ok);
    }

    [Fact]
    public async Task UninstalledEnvironmentAndInvalidPointerCanBeRepairedFromSettings()
    {
        var temp = Directory.CreateTempSubdirectory("mixcut-sidecar-pointer-");
        try
        {
            var service = new SidecarService(temp.FullName, temp.FullName);
            Assert.Contains("尚未安装", (await service.CheckAsync(null, default)).Error);
            File.WriteAllText(Path.Combine(temp.FullName, "current.txt"), @"..\elsewhere");
            Assert.Contains("损坏", (await service.CheckAsync(null, default)).Error);
            Assert.Contains("安装脚本缺失", (await service.InstallAsync(null, default)).Error);
        }
        finally
        {
            File.Delete(Path.Combine(temp.FullName, "current.txt"));
            temp.Delete();
        }
    }

    private sealed class Collector(List<string> lines) : IProgress<string>
    {
        public void Report(string value) => lines.Add(value);
    }
}
