using System.IO;

namespace MixCut.Services.Export;

internal static class MatrixFilmExport
{
    // Other launchers keep their normal folder picker. The matrix launcher sets this for full films.
    internal static string? OutputDirectory => Environment.GetEnvironmentVariable("MIXCUT_FACTORY_OUTBOX");

    internal static async Task WriteAsync(string destination, string? matrixDirectory,
        Func<string, Task> render, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(matrixDirectory))
        {
            await render(destination);
            return;
        }

        var directory = Directory.CreateDirectory(matrixDirectory);
        var parent = directory.Parent ?? throw new IOException("请将工厂混剪目录设到磁盘的子文件夹。");
        var staging = Directory.CreateDirectory(Path.Combine(parent.FullName, $".mixcut-{Guid.NewGuid():N}"));
        var stagedFile = Path.Combine(staging.FullName, "film.mp4");
        var replacing = File.Exists(destination);
        try
        {
            await render(stagedFile);
            cancellationToken.ThrowIfCancellationRequested();
            File.Move(stagedFile, destination, overwrite: replacing);
        }
        finally
        {
            try { staging.Delete(recursive: true); }
            catch (IOException ex) { Serilog.Log.Warning(ex, "无法清理混剪暂存目录 {Directory}", staging.FullName); }
            catch (UnauthorizedAccessException ex) { Serilog.Log.Warning(ex, "无法清理混剪暂存目录 {Directory}", staging.FullName); }
        }
    }
}
