using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using MixCut.Services.AI;
using MixCut.Services.ASR;
using MixCut.Services.SceneDetection;
using MixCut.Services.VideoProcessing;
using MixCut.Utilities;

namespace MixCut.Services.Content;

internal sealed class BenchmarkAnalysisService
{
    internal ContentBridge Bridge { get; }
    private readonly SceneDetectionService _scenes;
    private readonly ASRService _asr;
    private readonly FFmpegRunner _ffmpeg;

    public BenchmarkAnalysisService(AppSettings settings, AIProviderManager providers, SceneDetectionService scenes,
        ASRService asr, FFmpegRunner ffmpeg)
    {
        Bridge = new(settings, providers, this);
        (_scenes, _asr, _ffmpeg) = (scenes, asr, ffmpeg);
    }

    internal Task<JsonObject> ExtractTemplateAsync(string videoId, int revision, string? subtitle,
        Action<string> progress, CancellationToken token) =>
        Bridge.RunAsync(new JsonObject { ["action"] = "extract", ["id"] = videoId, ["rev"] = revision,
            ["subtitle"] = subtitle }, progress, token);

    private static string ReferenceFile(JsonNode request)
    {
        var id = request["id"]?.ToString() ?? "";
        var path = Path.GetFullPath(request["path"]?.ToString() ?? "");
        var folder = Path.GetFullPath(Path.Combine(ReferenceMedia.DataDirectory(), "references", id));
        if (id.Length != 64 || !id.All(Uri.IsHexDigit)
            || !string.Equals(Path.GetDirectoryName(path), folder, StringComparison.OrdinalIgnoreCase)
            || Path.GetFileNameWithoutExtension(path) != "reference" || !File.Exists(path))
            throw new InvalidDataException("找不到该对标原片。");
        return path;
    }

    internal async Task<JsonObject> ReadMediaAsync(JsonNode request, Action<string> progress, CancellationToken token)
    {
        var path = ReferenceFile(request);
        var duration = request["duration"]!.GetValue<double>();
        progress("正在用 MixCut 检测镜头切换");
        var cuts = await _scenes.DetectScenesAsync(path, cancellationToken: token, durationSec: duration);
        var result = new JsonObject { ["cuts"] = JsonSerializer.SerializeToNode(cuts.Select(c => c.Time)),
            ["cues"] = new JsonArray() };
        if (request["transcribe"]!.GetValue<bool>())
        {
            progress("正在用 MixCut Whisper 识别对标原片口播");
            var transcript = await _asr.TranscribeAsync(path, videoDurationSec: duration, cancellationToken: token);
            result["cues"] = JsonSerializer.SerializeToNode(transcript.Sentences.Where(s => s.EndTime > s.StartTime && s.StartTime < duration)
                .Select(s => new { start = Math.Max(0, s.StartTime), end = Math.Min(duration, s.EndTime), text = s.Text }));
        }
        return result;
    }

    internal async Task<List<byte[]>> ReadFramesAsync(JsonArray requests, CancellationToken token)
    {
        var result = new List<byte[]>();
        foreach (var item in requests)
        {
            var path = ReferenceFile(item!);
            var time = item!["time"]!.GetValue<double>().ToString("0.######", CultureInfo.InvariantCulture);
            var jpeg = await _ffmpeg.RunAsync(["-v", "error", "-ss", time, "-i", path, "-frames:v", "1",
                "-vf", "scale=512:512:force_original_aspect_ratio=decrease", "-c:v", "mjpeg", "-q:v", "4", "-f", "image2pipe", "-"],
                cancellationToken: token);
            if (jpeg.Length == 0) throw new InvalidDataException($"无法读取 {time} 秒的关键帧。");
            result.Add(jpeg);
        }
        return result;
    }
}
