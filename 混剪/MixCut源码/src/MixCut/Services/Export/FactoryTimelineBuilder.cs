using System.IO;
using System.Security.Cryptography;
using MixCut.Services.Dubbing;

namespace MixCut.Services.Export;

/// <summary>工厂现场导出前的无损输入快照；仅提取已有选择，不生成或改写素材。</summary>
internal static class FactoryTimelineBuilder
{
    internal sealed record AudioSelection(string Mode, string? Path, double? Start, double? End, string? OriginalHash, string? SegmentBgm);
    internal sealed record Caption(string Text, double Start, double End);
    internal sealed record Mask(string Style, double X, double Y, double Width, double Height);
    internal sealed record Shot(string Path, string Sha256, double Start, double End, double Fps, AudioSelection Audio,
        IReadOnlyList<Caption> Captions, int FreezeFrames, double TrailingSilence, Mask? SubtitleMask);
    internal sealed record Timeline(IReadOnlyList<Shot> Shots, string? BackgroundMusic, double BackgroundVolume,
        ExportResolution Resolution, ExportCodec Codec, ExportQuality Quality);

    private static async Task<string> ShaAsync(string path, CancellationToken token)
    {
        await using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read, 81920, true);
        return Convert.ToHexString(await SHA256.HashDataAsync(stream, token)).ToLowerInvariant();
    }

    internal static async Task<Timeline> FromAsync(ExportInput input, ExportConfig config, CancellationToken token = default)
    {
        var shots = new List<Shot>();
        foreach (var s in input.Segments)
        {
            if (s.Fps <= 0 || s.EndFrame <= s.StartFrame) throw new InvalidDataException("分镜时间无效。");
            var a = s.Audio;
            shots.Add(new(s.Path, await ShaAsync(s.Path, token), s.StartSeconds, s.EndSeconds, s.Fps,
                a == null ? new("original", null, null, null, null, null) : new("vocals", a.Path, a.StartSeconds, a.EndSeconds, null, null),
                [], 0, 0, null));
        }
        if (shots.Count == 0) throw new InvalidDataException("没有可导出的分镜。");
        return new(shots, config.BgmPath, config.BgmVolume, config.Resolution, config.Codec, config.Quality);
    }

    internal static async Task<Timeline> FromAsync(DubExportInput input, ExportConfig config, CancellationToken token = default)
    {
        var shots = new List<Shot>();
        foreach (var s in input.Segments)
        {
            if (s.Fps <= 0 || s.EndFrame <= s.StartFrame) throw new InvalidDataException("分镜时间无效。");
            var vocals = s.Vocals;
            var audio = !s.IsVoiceLocked && s.DubAudioPath != null ? new AudioSelection("dub", s.DubAudioPath, null, null, null, s.BgmAudioPath) :
                vocals != null ? new AudioSelection("vocals", Path.Combine(Utilities.AppPaths.StemsDirectory(vocals.SourceVideoHash), "vocals.wav"), vocals.Start, vocals.End, vocals.SourceVideoHash, s.BgmAudioPath) :
                new AudioSelection("original", null, null, null, null, s.BgmAudioPath);
            var mask = s.HasHardSubtitle ? new Mask(s.MaskStyleRaw, s.MaskRect.X, s.MaskRect.Y, s.MaskRect.Width, s.MaskRect.Height) : null;
            shots.Add(new(s.VideoPath, await ShaAsync(s.VideoPath, token), s.StartFrame / s.Fps, s.EndFrame / s.Fps, s.Fps,
                audio, s.CaptionLines.Select(c => new Caption(c.Text, c.Start, c.End)).ToArray(), s.FreezePadFrames, s.TrailingSilence, mask));
        }
        if (shots.Count == 0) throw new InvalidDataException("没有可导出的分镜。");
        return new(shots, config.BgmPath, config.BgmVolume, config.Resolution, config.Codec, config.Quality);
    }
}
