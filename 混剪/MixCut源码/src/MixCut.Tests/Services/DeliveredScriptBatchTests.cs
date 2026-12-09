using System;
using System.IO;
using Microsoft.Data.Sqlite;
using MixCut.Services.Publishing;
using Xunit;

namespace MixCut.Tests.Services;

public class DeliveredScriptBatchTests
{
    [Fact]
    public void NewAndHistoricalBatchesKeepTitlesKeysAndHashes()
    {
        var root = Path.Combine(Path.GetTempPath(), "mixcut-delivery-" + Guid.NewGuid());
        var production = Path.Combine(root, "矩阵制片");
        var data = Path.Combine(production, "内容生产数据");
        Directory.CreateDirectory(data);
        try
        {
            using (var db = new SqliteConnection($"Data Source={Path.Combine(production, "交付记录.sqlite3")};Pooling=False"))
            {
                db.Open(); using var q = db.CreateCommand();
                q.CommandText = "CREATE TABLE films(channel TEXT,id TEXT,name TEXT,sha TEXT); INSERT INTO films VALUES ('factory','content:new:0','new.mp4','newsha'),('factory','content:old:0','old.mp4','oldsha')"; q.ExecuteNonQuery();
            }
            using (var db = new SqliteConnection($"Data Source={Path.Combine(data, "content.sqlite3")};Pooling=False"))
            {
                db.Open(); using var q = db.CreateCommand();
                q.CommandText = "CREATE TABLE script_batches(id TEXT PRIMARY KEY,rev INTEGER,data TEXT); CREATE TABLE refs(id TEXT,data TEXT); INSERT INTO script_batches VALUES ('new',1,'{\"name\":\"新批次\",\"items\":[{\"title\":\"新标题\",\"tags\":[\"甲\"]}]}'); INSERT INTO refs VALUES ('ref-old','{\"template\":{\"name\":\"旧来源\"},\"batch\":{\"id\":\"old\",\"rows\":[{\"title\":\"旧标题\",\"tags\":[\"乙\"]}]}}')"; q.ExecuteNonQuery();
            }
            var batches = PublishSources.Delivered(root, data);
            var current = Assert.Single(batches, b => b.Name == "新批次");
            var a = Assert.Single(current.Films);
            Assert.Equal("new", a.BatchKey); Assert.Equal("新标题", a.Title); Assert.Equal("甲", a.Tags); Assert.Equal("newsha", a.ExpectedSha);
            var historical = Assert.Single(batches, b => b.Name == "旧来源 · old");
            var b = Assert.Single(historical.Films);
            Assert.Equal("ref-old", b.BatchKey); Assert.Equal("旧标题", b.Title); Assert.Equal("乙", b.Tags); Assert.Equal("oldsha", b.ExpectedSha);
        }
        finally { SqliteConnection.ClearAllPools(); Directory.Delete(root, true); }
    }
}
