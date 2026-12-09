namespace MixCut.Services.Content;

internal static class CreativeBatchPolicy
{
    internal static string? TranscribeSkipReason(string sourceStatus)
    {
        if (sourceStatus != "缺原文") return "已有原文或需要核对，跳过";
        return null; // Backend checks sidecar subtitles before audio or screen review.
    }
    // Existing drafts must never be replaced by a batch; uncertain inputs need a human.
    internal static string? SkipReason(bool hasVariants, string sourceStatus, string kind)
    {
        if (hasVariants) return "已有变体，保留";
        if (sourceStatus is not ("已提供" or "待核转写" or "画面字幕")) return $"{sourceStatus}，请先核对";
        if (kind is not ("spoken" or "subtitles")) return "请先确认口播或字幕片型";
        return null;
    }
}
