using System.Text.Json.Nodes;

namespace MixCut.Services.Content;

internal sealed record FeishuConflict(string RefId, string VariantId, string Label);
internal sealed record FeishuPendingDraft(string RefId, string VariantId, string Label);
internal static class FeishuReviewState
{
    internal static IReadOnlyList<FeishuConflict> Conflicts(JsonObject result)
    {
        var rows=result["conflicts"] as JsonArray ?? [];
        return rows.OfType<JsonObject>().Select(x=>new FeishuConflict(x["ref_id"]?.ToString()??"",x["variant_id"]?.ToString()??"",$"{x["message"]}\n本地：{x["local_title"]}\n{x["local_body"]}\n飞书：{x["remote_title"]}\n{x["remote_body"]}"))
            .Where(x=>x.RefId.Length>0 && x.VariantId.Length>0).ToList();
    }
    internal static IReadOnlyList<FeishuPendingDraft> Pending(JsonArray sources)
    {
        var result=new List<FeishuPendingDraft>();
        foreach(var source in sources.OfType<JsonObject>())
        {
            var refId=source["id"]?.ToString()??"";
            if (refId.Length==0 || source["kind"]?.ToString()!="spoken") continue;
            foreach(var variant in (source["variants"] as JsonArray ?? []).OfType<JsonObject>())
            {
                var id=variant["id"]?.ToString()??"";
                if(id.Length==0 || !IsPending(variant)) continue;
                var title=string.Join(" ",(variant["title_lines"] as JsonArray ?? []).Select(x=>x?.ToString()));
                result.Add(new(refId,id,$"{source["title"]} · {title}"));
            }
        }
        return result;
    }
    internal static bool IsPending(JsonObject? variant) => variant?["status"]?.ToString()=="待审批";
    internal static string Badge(JsonObject variant)
    {
        var status=variant["feishu_status"]?.ToString();var message=variant["feishu_message"]?.ToString();
        return string.IsNullOrWhiteSpace(status) ? "未送飞书" : string.Join(" ",new[]{status,message}.Where(x=>!string.IsNullOrWhiteSpace(x)));
    }
}
