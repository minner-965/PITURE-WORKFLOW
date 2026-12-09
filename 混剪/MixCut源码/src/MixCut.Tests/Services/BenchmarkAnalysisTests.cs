using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging.Abstractions;
using MixCut.Data;
using MixCut.Models;
using MixCut.Services.AI;
using MixCut.Services.Content;
using MixCut.ViewModels;
using Xunit;

namespace MixCut.Tests.Services;

[CollectionDefinition("Benchmark data path", DisableParallelization = true)]
public class BenchmarkDataCollection { }

[Collection("Benchmark data path")]
public class BenchmarkAnalysisTests
{
    [Theory]
    [InlineData(AIProviderType.Claude, "claude-sonnet-4-6", true, "image")]
    [InlineData(AIProviderType.Custom, "qwen2.5-vl", true, "image_url")]
    [InlineData(AIProviderType.Deepseek, "deepseek-chat", false, null)]
    public void VisionUsesTheSelectedModelAndFormat(AIProviderType type, string model, bool images, string? block)
    {
        var client = new OpenAICompatibleClient(type, "", model, "", NullLogger.Instance);
        Assert.Equal(images, client.SupportsImages);
        if (block == null) return;
        var content = JsonSerializer.SerializeToElement(client.ImageRequestBody("分类", [new byte[]{255,216,255}]))
            .GetProperty("messages")[0].GetProperty("content");
        Assert.Equal(block, content[0].GetProperty("type").GetString());
        Assert.Contains("/9j/", content[0].ToString());
        Assert.Equal("分类", content[1].GetProperty("text").GetString());
    }

    [Fact]
    public void RegisteredAndLaterAttachedCopiesAreExcludedFromLibraryAndCandidates()
    {
        var directory = Directory.CreateTempSubdirectory("mixcut-04-test-");
        var previous = Environment.GetEnvironmentVariable("MIXCUT_CONTENT_DATA");
        try
        {
            Environment.SetEnvironmentVariable("MIXCUT_CONTENT_DATA", directory.FullName);
            var reference = Path.Combine(directory.FullName, "reference.mp4");
            var alias = Path.Combine(directory.FullName, "renamed.mp4");
            var owned = Path.Combine(directory.FullName, "owned.mp4");
            File.WriteAllBytes(reference, [12,15,71,34]);
            File.Copy(reference, alias);
            File.WriteAllBytes(owned, [12,15,71,35]);
            var digest = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(reference))).ToLowerInvariant();
            var registered = Guid.NewGuid();
            using (var index = new SqliteConnection($"Data Source={directory.FullName}/content.sqlite3;Pooling=False"))
            {
                index.Open();
                using var cmd = index.CreateCommand();
                cmd.CommandText = "CREATE TABLE refs(id TEXT, data TEXT); INSERT INTO refs VALUES($id,$doc)";
                cmd.Parameters.AddWithValue("$id",digest);
                cmd.Parameters.AddWithValue("$doc",JsonSerializer.Serialize(new { path=reference, bytes=4, native_ids=new[] {registered} }));
                cmd.ExecuteNonQuery();
            }
            var options = new DbContextOptionsBuilder<MixCutDbContext>()
                .UseSqlite($"Data Source={directory.FullName}/native.db;Pooling=False").Options;
            Guid keep = Guid.NewGuid();
            using (var db = new MixCutDbContext(options))
            {
                db.Database.EnsureCreated();
                var project = new Project();
                foreach (var (id,path) in new[] { (registered,reference), (Guid.NewGuid(),alias), (keep,owned) })
                {
                    var video = new Video { Id=id, LocalPath=path, ContentHash=ImportViewModel.ComputeFileHash(path) };
                    db.Add(new Segment { Video=video });
                    db.Add(new ProjectVideo { Project=project, Video=video });
                }
                db.SaveChanges();
            }
            using (var db = new MixCutDbContext(options))
            {
                Assert.Equal(3, db.Segments.IgnoreQueryFilters().Count());
                Assert.Equal(keep, db.Videos.Single().Id);
                Assert.Equal(keep, db.Segments.Select(s => s.VideoId).Single());
                Assert.Equal(keep, db.ProjectVideos.Select(p => p.VideoId).Single());
            }
            Assert.Throws<InvalidOperationException>(() => ReferenceMedia.CheckFiles([alias]));
            ReferenceMedia.CheckFiles([owned]);
        }
        finally
        {
            Environment.SetEnvironmentVariable("MIXCUT_CONTENT_DATA", previous);
            SqliteConnection.ClearAllPools();
            directory.Delete(true);
        }
    }
}
