using MixCut.Services.Content;
using Xunit;

namespace MixCut.Tests;

public class CreativeBatchPolicyTests
{
    [Theory]
    [InlineData(true, "已提供", "spoken")]
    [InlineData(false, "缺原文", "spoken")]
    [InlineData(false, "疑似幻觉", "subtitles")]
    [InlineData(false, "已提供", "unknown")]
    [InlineData(false, "已提供", "fixed")]
    public void UnsafeRowsAreSkipped(bool existing, string status, string kind) =>
        Assert.NotNull(CreativeBatchPolicy.SkipReason(existing, status, kind));

    [Theory]
    [InlineData("spoken")]
    [InlineData("subtitles")]
    public void ReadyRowsCanGenerate(string kind) =>
        Assert.Null(CreativeBatchPolicy.SkipReason(false, "已提供", kind));

    [Fact]
    public void VerifiedScreenNarrativeCanGenerate() =>
        Assert.Null(CreativeBatchPolicy.SkipReason(false, "画面字幕", "subtitles"));

    [Fact]
    public void UnverifiedTranscriptCanGenerateWithBackendWarning() =>
        Assert.Null(CreativeBatchPolicy.SkipReason(false, "待核转写", "spoken"));

    [Theory]
    [InlineData("已提供")]
    [InlineData("疑似幻觉")]
    [InlineData("画面固定文字")]
    public void ExtractionDoesNotOverwriteOrGuess(string status) =>
        Assert.NotNull(CreativeBatchPolicy.TranscribeSkipReason(status));

    [Fact]
    public void MissingSourceGoesToBackendForSubtitleOrAudio() =>
        Assert.Null(CreativeBatchPolicy.TranscribeSkipReason("缺原文"));
}
