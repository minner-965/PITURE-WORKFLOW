using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using MixCut.Services.Dubbing;

namespace MixCut.Services.Export;

/// <summary>使用 WHFactory 现场引擎导出工厂方案；遇到未支持的配置明确停止，不静默改动。</summary>
internal static class FactorySiteExport
{
    private static string Python => Path.Combine(Utilities.PortablePaths.Workspace, "WHFactory", "runtime", "python", "python.exe");
    private static string Launcher => Path.Combine(Utilities.PortablePaths.Workspace, "WHFactory", "project", "work", "migration_factory", "runtime", "run.py");
    private static string Adapter => Path.Combine(Utilities.PortablePaths.Workspace, "WHFactory", "project", "work", "wanwuhui_1125", "mixcut_adapter.py");

    internal static async Task ExportAsync(ExportInput input, string title, string output, ExportConfig config, DubExportService audioService, Action<double> progress, CancellationToken token) =>
        await RenderAsync(await FactoryTimelineBuilder.FromAsync(input, config, token), title, output, audioService, progress, token);
    internal static async Task ExportAsync(DubExportInput input, string title, string output, ExportConfig config, DubExportService audioService, Action<double> progress, CancellationToken token)
    {
        if (!input.Segments.Any(s => s.HasHardSubtitle || s.FreezePadFrames != 0 || s.BgmAudioPath != null))
        {
            await RenderAsync(await FactoryTimelineBuilder.FromAsync(input, config, token), title, output, audioService, progress, token);
            return;
        }
        var root=Environment.GetEnvironmentVariable("MIXCUT_CONTENT_DATA") ?? Path.Combine(Utilities.AppPaths.Root,"factory-prepared");
        var dir=Directory.CreateDirectory(Path.Combine(root,"现场预处理",Guid.NewGuid().ToString("N"))); bool success=false;
        try
        {
            var prepared=new List<DubSegmentSpec>(); var parents=new Dictionary<string,(string Sha,double Offset)>(); var provenance=new List<object>(); int index=0;
            var allLines=input.Segments.SelectMany(s => s.IsVoiceLocked ? [] : s.CaptionLines.Select(line => line.Text)).ToArray();
            var allDisplay=await CaptionDisplay.TransformAsync(allLines,token); int lineOffset=0;
            foreach(var s in input.Segments)
            {
                int lineCount=s.IsVoiceLocked ? 0 : s.CaptionLines.Count;
                var segmentDisplay=allDisplay.Skip(lineOffset).Take(lineCount).ToArray(); lineOffset+=lineCount;
                if (!s.HasHardSubtitle && s.FreezePadFrames==0 && s.BgmAudioPath==null) { prepared.Add(s); continue; }
                string file=Path.Combine(dir.FullName,$"segment-{index++:D3}.mp4");
                await using var source=File.OpenRead(s.VideoPath); string sha=Convert.ToHexString(await SHA256.HashDataAsync(source,token)).ToLowerInvariant();
                await audioService.ExportSingleSegmentAsync(s,input.MaxWidth,input.MaxHeight,file,config,token,segmentDisplay);
                var (fps,frames)=await ProbeFramesAsync(file,token);
                parents[file]=(sha,s.StartFrame/s.Fps);
                provenance.Add(new { prepared=file, source=s.VideoPath, source_sha256=sha, source_start=s.StartFrame/s.Fps, source_end=s.EndFrame/s.Fps, mask=s.HasHardSubtitle, freeze_frames=s.FreezePadFrames, segment_bgm=s.BgmAudioPath });
                prepared.Add(new DubSegmentSpec(file,0,frames,fps,[],false,s.MaskStyleRaw,s.MaskRect,true,null,0,0,null));
            }
            await RenderAsync(await FactoryTimelineBuilder.FromAsync(new DubExportInput(prepared,input.MaxWidth,input.MaxHeight),config,token),title,output,audioService,progress,token,parents);
            await using var rendered=File.OpenRead(output); string outputSha=Convert.ToHexString(await SHA256.HashDataAsync(rendered,token)).ToLowerInvariant();
            await File.WriteAllTextAsync(Path.Combine(dir.FullName,"provenance.json"),JsonSerializer.Serialize(new { output_sha256=outputSha, shots=provenance }),new UTF8Encoding(false),token);
            success=true;
        }
        finally { if(!success) { try { dir.Delete(true); } catch(IOException) { } catch(UnauthorizedAccessException) { } } }
    }

    private static async Task<(double Fps,int Frames)> ProbeFramesAsync(string file,CancellationToken token)
    {
        var info=new ProcessStartInfo((Utilities.PortablePaths.Get("ffprobe") ?? Path.Combine(Utilities.PortablePaths.Workspace, "WHFactory", "runtime", "MixCut", "bin", "ffprobe.exe"))) { UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true };
        foreach(var arg in new[]{"-v","error","-count_frames","-select_streams","v:0","-show_entries","stream=avg_frame_rate,nb_read_frames","-of","json",file}) info.ArgumentList.Add(arg);
        using var process=Process.Start(info) ?? throw new ExportException("无法检查预处理镜头。");
        var output=process.StandardOutput.ReadToEndAsync(token);var error=process.StandardError.ReadToEndAsync(token);await process.WaitForExitAsync(token);await error;
        if(process.ExitCode!=0) throw new ExportException("无法检查预处理镜头。");
        using var json=JsonDocument.Parse(await output);var stream=json.RootElement.GetProperty("streams")[0];
        var fraction=stream.GetProperty("avg_frame_rate").GetString()!.Split('/');
        double fps=double.Parse(fraction[0],System.Globalization.CultureInfo.InvariantCulture)/double.Parse(fraction[1],System.Globalization.CultureInfo.InvariantCulture);
        int frames=int.Parse(stream.GetProperty("nb_read_frames").GetString()!,System.Globalization.CultureInfo.InvariantCulture);
        if(fps<=0 || frames<=0) throw new ExportException("预处理镜头的帧率或帧数无效。");
        return (fps,frames);
    }

    private static async Task<bool> HasAudioAsync(string file, CancellationToken token)
    {
        string probe=(Utilities.PortablePaths.Get("ffprobe") ?? Path.Combine(Utilities.PortablePaths.Workspace, "WHFactory", "runtime", "MixCut", "bin", "ffprobe.exe"));
        if (!File.Exists(probe)) throw new ExportException("现场音轨检查组件不可用。");
        var info=new ProcessStartInfo(probe) { UseShellExecute=false, CreateNoWindow=true, RedirectStandardOutput=true, RedirectStandardError=true };
        foreach(var a in new[]{"-v","error","-select_streams","a:0","-show_entries","stream=index","-of","csv=p=0",file}) info.ArgumentList.Add(a);
        using var process=Process.Start(info) ?? throw new ExportException("无法检查原音轨。");
        var output=process.StandardOutput.ReadToEndAsync(token);var error=process.StandardError.ReadToEndAsync(token);
        await process.WaitForExitAsync(token); await error;
        if(process.ExitCode!=0) throw new ExportException("无法检查素材音轨，请核对文件。");
        return !string.IsNullOrWhiteSpace(await output);
    }

    private static async Task RenderAsync(FactoryTimelineBuilder.Timeline timeline, string title, string output, DubExportService audioService, Action<double> progress, CancellationToken token, IReadOnlyDictionary<string,(string Sha,double Offset)>? parents = null)
    {
        if (!File.Exists(Python) || !File.Exists(Launcher) || !File.Exists(Adapter)) throw new ExportException("现场工厂混剪组件不可用，请检查工厂程序安装。");
        if (timeline.Resolution != ExportResolution.P1080 || timeline.Codec is ExportCodec.H265 or ExportCodec.H265Hardware || timeline.Quality != ExportQuality.High)
            throw new ExportException("现场工厂引擎当前支持1080p高画质H.264；请调整导出设置后重试。");
        title = string.IsNullOrWhiteSpace(title) ? "工厂混剪" : title.Trim();
        if (title.Length > 24) throw new ExportException("现场引擎标题最多支持24个字符，请缩短方案名称。");
        var lines = title.Length <= 12 ? new[] { title } : new[] { title[..12], title[12..] };
        var shots = new List<object>(); var subtitles = new List<(string Text, int First, int Last)>(); int frame = 0;
        foreach (var s in timeline.Shots)
        {
            token.ThrowIfCancellationRequested();
            double seconds=s.End-s.Start; int count=Math.Max(1,(int)Math.Ceiling(seconds*25-1e-8));
            bool sourceHasAudio = s.Audio.Mode != "original" || await HasAudioAsync(s.Path,token);
            object audio = parents != null && parents.ContainsKey(s.Path) ? new { mode="existing", file=s.Path } : s.Audio.Mode switch
            {
                "original" when !sourceHasAudio => new { mode="silent" },
                "original" => new { mode="original", file=s.Path, start=s.Start, end=s.End },
                "vocals" => new { mode="original", file=s.Audio.Path, start=s.Audio.Start, end=s.Audio.End },
                "dub" => new { mode="existing", file=s.Audio.Path },
                _ => throw new ExportException("所选音轨类型暂不受现场引擎支持。")
            };
            var shot=new Dictionary<string,object?> { ["file"]=s.Path,["sha256"]=s.Sha256,["start"]=s.Start,["end"]=s.End,["first"]=frame,["last"]=frame+count,["audio"]=audio };
            if (parents != null && parents.TryGetValue(s.Path,out var parent)) { shot["original_sha256"]=parent.Sha; shot["original_offset"]=parent.Offset; }
            shots.Add(shot);
            foreach(var c in s.Captions)
            {
                int first=frame+(int)Math.Round(c.Start*25),last=frame+(int)Math.Round(c.End*25);
                if(first<frame || last>frame+count || last<=first) throw new ExportException("字幕时间超出分镜，请先调整字幕时间。");
                if(subtitles.Count>0 && subtitles[^1].Text==c.Text && subtitles[^1].Last==first)
                    subtitles[^1]=(c.Text,subtitles[^1].First,last);
                else subtitles.Add((c.Text,first,last));
            }
            frame+=count;
        }
        if(subtitles.Zip(subtitles.Skip(1)).Any(x=>x.First.Last>x.Second.First))
            throw new ExportException("当前字幕时间有重叠，请先调整字幕时间。");
        var payload = new { version=1, title, title_lines=lines, focus=title[..Math.Min(2,title.Length)], output_file=Path.GetFullPath(output),
            audio_mode="mixed", subtitles=subtitles.Select(c=>new { text=c.Text, first=c.First, last=c.Last }).ToArray(), shots };
        string request=Path.Combine(Path.GetTempPath(),"mixcut-factory-request-"+Guid.NewGuid().ToString("N")+".json");
        try
        {
            await File.WriteAllTextAsync(request, JsonSerializer.Serialize(payload), new UTF8Encoding(false), token);
            var info = new ProcessStartInfo(Python) { UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8 };
            foreach(string arg in new[]{"-B","-u","-X","utf8",Launcher,"--python",Adapter,"--request",request}) info.ArgumentList.Add(arg);
            using var process=Process.Start(info) ?? throw new ExportException("无法启动现场工厂混剪引擎。");
            using var registration=token.Register(()=> { try { if(!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { } });
            var stderr=process.StandardError.ReadToEndAsync(token); JsonElement? result=null; string? failure=null;
            while(await process.StandardOutput.ReadLineAsync(token) is { } line)
            {
                try { using var json=JsonDocument.Parse(line);var item=json.RootElement;
                    if(item.TryGetProperty("type",out var kind)) switch(kind.GetString()) {
                        case "result": result=item.Clone(); break;
                        case "error": failure=item.TryGetProperty("message",out var msg)?msg.GetString():null; break;
                        case "progress": progress(.5); break;
                    }
                } catch(JsonException) { }
            }
            await process.WaitForExitAsync(token); var diagnostic=await stderr;
            if(process.ExitCode!=0 || result==null) { Serilog.Log.Warning("工厂现场导出失败：{Detail}",diagnostic); throw new ExportException("现场工厂导出未完成："+(failure??"请检查素材与现场配置。")); }
            string file=result.Value.GetProperty("file").GetString()??"", expected=result.Value.GetProperty("sha256").GetString()??"";
            if(!string.Equals(Path.GetFullPath(file),Path.GetFullPath(output),StringComparison.OrdinalIgnoreCase) || !File.Exists(file)) throw new ExportException("现场引擎没有返回预期的成片。");
            await using var stream=File.OpenRead(file); string sha=Convert.ToHexString(await SHA256.HashDataAsync(stream,token));
            if(!sha.Equals(expected,StringComparison.OrdinalIgnoreCase)) throw new ExportException("现场成片内容校验失败。");
            await stream.DisposeAsync();
            if(timeline.BackgroundMusic is { } music)
            {
                await audioService.ApplyBackgroundMusicAsync(output,music,timeline.BackgroundVolume,token);
                await using var finalStream=File.OpenRead(output); string finalSha=Convert.ToHexString(await SHA256.HashDataAsync(finalStream,token)).ToLowerInvariant();
                await using var bgmStream=File.OpenRead(music); string bgmSha=Convert.ToHexString(await SHA256.HashDataAsync(bgmStream,token)).ToLowerInvariant();
                string manifest=result.Value.TryGetProperty("manifest",out var m)?m.GetString()??"":"";
                if(!File.Exists(manifest)) throw new ExportException("现场音频交付记录缺失，无法保留背景音乐溯源。");
                string record=Path.Combine(Path.GetDirectoryName(manifest)!,"mixcut-bgm-postprocess.json");
                await File.WriteAllTextAsync(record,JsonSerializer.Serialize(new { onsite_sha256=expected, final_sha256=finalSha, bgm_file=music, bgm_sha256=bgmSha, volume=timeline.BackgroundVolume }),new UTF8Encoding(false),token);
            }
            progress(1);
        }
        finally { try { File.Delete(request); } catch(IOException) { } catch(UnauthorizedAccessException) { } }
    }
}
