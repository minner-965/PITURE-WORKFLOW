using System.ComponentModel.DataAnnotations.Schema;
namespace MixCut.Services.Publishing;

public sealed class PublishTask
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public string Platform { get; set; } = "";
    public Guid? AccountId { get; set; }
    public string BatchKey { get; set; } = "";
    public string ContentType { get; set; } = "";
    public string PublishTextHash { get; set; } = "";
    public string SourceApprovalId { get; set; } = "";
    public string UploadEvidence { get; set; } = "";
    public string VideoPath { get; set; } = "";
    public string VideoSha256 { get; set; } = "";
    public string Title { get; set; } = "";
    public string Description { get; set; } = "";
    public string Tags { get; set; } = "";
    public DateTime CreatedAt { get; set; } = DateTime.Now;
    public DateTime? ScheduledAt { get; set; }
    public DateTime? ConfirmedAt { get; set; }
    public DateTime? StartedAt { get; set; }
    public DateTime? PublishedAt { get; set; }
    public string Status { get; set; } = "draft";
    public string PostUrl { get; set; } = "";
    public string Error { get; set; } = "";
    public string Screenshot { get; set; } = "";
    public bool NeedsLogin { get; set; }
    public bool AutoImported { get; set; }
    public string InboxOrigin { get; set; } = "";
    public bool DirectConnection { get; set; }
    public bool IsTest { get; set; }
    public bool RequirePublic { get; set; }
    public string PlanNote { get; set; } = "";
    [NotMapped] public string PlanLabel => NeedsLogin ? "需要先扫码" : PlanNote;
    [NotMapped] public string AccountName { get; set; } = "";
    [NotMapped] public string PlatformLabel => PublishPlatforms.Names[Platform];
    [NotMapped]
    public string StatusLabel => Status switch
    {
        "draft" => "草稿",
        "confirmed" => "已确认",
        "publishing" => "发布中",
        "submitted_pending" => "已提交，核对中",
        "verification_pending" => "等待人工验证",
        "published" => "已发布",
        "failed" => "失败",
        "withdrawn" => "已撤回",
        _ => Status
    };
    [NotMapped]
    public DateTime? OccupiedAt => Status switch
    {
        "published" => PublishedAt,
        "publishing" or "submitted_pending" or "verification_pending" => StartedAt ?? ScheduledAt,
        "draft" or "confirmed" => ScheduledAt,
        _ => null
    };
}
