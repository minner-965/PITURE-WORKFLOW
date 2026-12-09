using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MixCut.Services.Content;

/// <summary>同一条持久化通知只提示一次；服务端记录恢复后可产生新的事件。</summary>
internal sealed class FeishuNoticeTracker
{
    private readonly Dictionary<string,string> _seen;
    internal FeishuNoticeTracker(Dictionary<string,string>? seen=null) => _seen=seen ?? new();
    internal IReadOnlyDictionary<string,string> Seen => _seen;
    internal bool Clear(string kind) => _seen.Remove(kind);
    internal List<string> Observe(JsonArray notices)
    {
        var messages=new List<string>();
        foreach (var item in notices.OfType<JsonObject>())
        {
            var kind=item["kind"]?.ToString()??"";var at=item["at"]?.ToString()??"";var message=item["message"]?.ToString()??"";
            if (kind.Length==0 || at.Length==0 || message.Length==0) continue;
            var key=at+"\n"+message;
            if (_seen.TryGetValue(kind,out var prior) && prior==key) continue;
            _seen[kind]=key;messages.Add(message);
        }
        return messages;
    }
    internal static FeishuNoticeTracker Load(string path)
    {
        try { return new(JsonSerializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(path))); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException) { return new(); }
    }
    internal void Save(string path)
    {
        var tmp=path+".tmp";
        File.WriteAllText(tmp,JsonSerializer.Serialize(_seen));File.Move(tmp,path,true);
    }
}
