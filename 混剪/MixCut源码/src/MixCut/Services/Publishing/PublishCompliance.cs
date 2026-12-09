using System.IO;
using System.Text;
using System.Text.Json;

namespace MixCut.Services.Publishing;

internal sealed record PublishWord(string Word, string Category);

internal static class PublishCompliance
{
    internal static IReadOnlyList<PublishWord> LoadBlocked(string? rulesFile = null)
    {
        rulesFile ??= Environment.GetEnvironmentVariable("MIXCUT_CONTENT_RULES")
            ?? Path.Combine(Environment.GetEnvironmentVariable("MIXCUT_DATA_ROOT") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "MixCut"),
                "compliance", "forbidden_words.json");
        string path = File.Exists(rulesFile) ? rulesFile
            : Path.Combine(AppContext.BaseDirectory, "Resources", "Brand", "forbidden_words.json");
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            var blocked = new List<PublishWord>();
            foreach (var group in doc.RootElement.GetProperty("categories").EnumerateArray())
            {
                var name = group.GetProperty("name").GetString();
                var level = group.GetProperty("level").GetString();
                var words = group.GetProperty("words");
                if (string.IsNullOrWhiteSpace(name) || level is not ("block" or "warn") || words.GetArrayLength() == 0)
                    throw new InvalidDataException("词库类别、等级或词条为空。");
                foreach (var item in words.EnumerateArray())
                {
                    var word = item.GetString();
                    if (string.IsNullOrWhiteSpace(word)) throw new InvalidDataException("词库中有空词条。");
                    if (level == "block") blocked.Add(new(word.Normalize(NormalizationForm.FormKC), name));
                }
            }
            return blocked;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException
            or KeyNotFoundException or InvalidDataException)
        {
            throw new InvalidOperationException("无法读取合规词库，请在「品牌与合规」检查并保存后再确认排期。", ex);
        }
    }

    internal static void CheckField(string field, string text, IReadOnlyList<PublishWord> blocked)
    {
        var normalized = text.Normalize(NormalizationForm.FormKC);
        var hit = blocked.FirstOrDefault(w => normalized.Contains(w.Word, StringComparison.OrdinalIgnoreCase));
        if (hit != null)
            throw new InvalidOperationException($"{field}含有禁止词「{hit.Word}」（{hit.Category}），请修改后再确认。");
    }
}
