using System.IO;
using MixCut.Services.Export;
using Xunit;

namespace MixCut.Tests.Services.Export;

public sealed class MatrixFilmExportTests
{
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task OnlyCompletedRendersReplaceThePreviousFilm(bool success)
    {
        var scratch = Directory.CreateTempSubdirectory();
        try
        {
            var ready = Directory.CreateDirectory(Path.Combine(scratch.FullName, "工厂混剪"));
            var film = Path.Combine(ready.FullName, "已确认的方案.mp4");
            await File.WriteAllTextAsync(film, "previous");
            async Task Render(string staging)
            {
                Assert.False(Path.GetFullPath(staging).StartsWith(ready.FullName + Path.DirectorySeparatorChar));
                await File.WriteAllTextAsync(staging, "new");
                Assert.Equal("previous", await File.ReadAllTextAsync(film));
                if (!success) throw new OperationCanceledException();
            }
            var export = MatrixFilmExport.WriteAsync(film, ready.FullName, Render, CancellationToken.None);
            if (success) await export;
            else await Assert.ThrowsAsync<OperationCanceledException>(() => export);
            Assert.Equal(success ? "new" : "previous", await File.ReadAllTextAsync(film));
            Assert.Single(scratch.GetDirectories());
            Assert.Single(ready.GetFiles());
        }
        finally { scratch.Delete(true); }
    }
}
