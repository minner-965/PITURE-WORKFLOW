using System.IO;
using System.Text.Json;
using MixCut.Services.Content;

namespace MixCut.Services.Publishing;

internal static class PublishDashboard
{
    internal static async Task WriteAsync(IEnumerable<PublishTask> tasks, CancellationToken token)
    {
        var folder = Environment.GetEnvironmentVariable("MIXCUT_PIPELINE_DASHBOARD");
        if (folder == null && ReferenceMedia.Workspace() is { } workspace)
            folder = Path.Combine(workspace, "矩阵制片", "看板", "mixcut");
        if (string.IsNullOrEmpty(folder)) return;
        Directory.CreateDirectory(folder);
        foreach (var task in tasks.Where(t => t.AutoImported && t.ContentType.Length > 0))
        {
            var key = $"publish-{task.Id:N}";
            var stage = task.Status switch { "draft" when task.ScheduledAt.HasValue => "已排期", "draft" => "新片",
                "confirmed" => "已排期", "publishing" => "发布中", "published" => "已发布", "failed" or "verification_pending" => "待处理", _ => task.StatusLabel };
            var timestamp = task.PublishedAt ?? task.StartedAt ?? task.ConfirmedAt ?? task.CreatedAt;
            var note = task.Error.Length > 0 ? task.Error : task.PlanNote;
            var payload = new { task_id = key, pipeline = "mixcut", title = task.Title, status = stage, content_type = task.ContentType,
                stages = new[] { new { name = "收件", status = "完成" }, new { name = "排期", status = task.ScheduledAt.HasValue ? "完成" : "等待" },
                    new { name = "发布", status = stage } }, overall_progress = task.Status switch { "published" => 1d, "publishing" => .8, "confirmed" => .55, _ => .33 },
                eta_seconds = (double?) null, log_tail = string.IsNullOrEmpty(note) ? Array.Empty<string>() : new[] { note },
                outputs = new { file = task.VideoPath, sha256 = task.VideoSha256, platform = task.Platform, account = task.AccountName, scheduled_at = task.ScheduledAt,
                    url = task.PostUrl, screenshot = task.Screenshot, receipt = task.UploadEvidence }, updated_at = timestamp.ToString("O") };
            var file = Path.Combine(folder, key + ".json");
            var contents = JsonSerializer.Serialize(payload, new JsonSerializerOptions { WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping });
            if (File.Exists(file) && await File.ReadAllTextAsync(file, token) == contents) continue;
            string temp = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try { await File.WriteAllTextAsync(temp, contents, token); File.Move(temp, file, true); }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }
    }
}
