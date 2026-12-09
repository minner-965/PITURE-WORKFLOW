using System.IO;
using MixCut.Models;
using MixCut.Services.Dubbing;
using MixCut.Services.Export;
using MixCut.Services.VideoProcessing;
using Xunit;
namespace MixCut.Tests.Services;
public class FactoryTimelineTests
{
    [Fact]
    public async Task PreservesOriginalAndSelectedDubbingWithoutFlattening()
    {
        string file = Path.GetTempFileName();
        try
        {
            await File.WriteAllTextAsync(file,"source");
            var normal = await FactoryTimelineBuilder.FromAsync(new ExportInput([new FrameClip(file, 30, 90, 30)], 1080, 1920), new ExportConfig());
            Assert.Equal((1.0,3.0,"original"), (normal.Shots[0].Start,normal.Shots[0].End,normal.Shots[0].Audio.Mode));
            var s = new DubSegmentSpec(file, 0, 60, 30, [new CaptionLine("原稿", 0, 1)], true, "Solid", new SubtitleMaskRect(.1,.2,.3,.4), false,
                "voice.wav", 3, .25, "music.wav");
            var dub = await FactoryTimelineBuilder.FromAsync(new DubExportInput([s],1080,1920), new ExportConfig());
            Assert.Equal("dub",dub.Shots[0].Audio.Mode); Assert.Equal("voice.wav",dub.Shots[0].Audio.Path);
            Assert.Equal("music.wav",dub.Shots[0].Audio.SegmentBgm); Assert.Equal("原稿",Assert.Single(dub.Shots[0].Captions).Text);
            Assert.Equal(3,dub.Shots[0].FreezeFrames); Assert.Equal(.25,dub.Shots[0].TrailingSilence); Assert.NotNull(dub.Shots[0].SubtitleMask);
        }
        finally { File.Delete(file); }
    }
}

