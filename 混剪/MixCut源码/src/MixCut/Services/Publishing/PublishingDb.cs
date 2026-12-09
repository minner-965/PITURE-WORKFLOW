using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;

namespace MixCut.Services.Publishing;

public static class PublishPlatforms
{
    public static readonly IReadOnlyDictionary<string, string> Names = new Dictionary<string, string>
    {
        ["douyin"] = "抖音",
        ["xiaohongshu"] = "小红书",
        ["channels"] = "视频号"
    };

    public static string Parse(string text) =>
        Names.FirstOrDefault(p => p.Key.Equals(text.Trim(), StringComparison.OrdinalIgnoreCase) ||
            p.Value == text.Trim()).Key ?? throw new ArgumentException($"无法识别平台「{text}」。");

    public static bool AiDeclarationEnabled(PublishPreferences p, string platform) => Parse(platform) switch
    {
        "douyin" => p.DeclareAiDouyin, "xiaohongshu" => p.DeclareAiXiaohongshu, "channels" => p.DeclareAiChannels, _ => false
    };

    public static string ParseStage(string text) => text.Trim().ToLowerInvariant() switch
    {
        "new" or "白号" => "new",
        "mature" or "老号" => "mature",
        _ => throw new ArgumentException($"无法识别阶段「{text}」，请使用白号或老号。")
    };
}

public static class PublishContentTypes
{
    // Extend this registry when another production pipeline is added.
    public static readonly IReadOnlyDictionary<string, string> Names = new Dictionary<string, string>
    { ["factory"] = "工厂混剪", ["article"] = "公众号科普" };
    public static bool Accepts(string configured, string contentType) =>
        string.IsNullOrEmpty(contentType) || configured.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Contains(contentType);
}

public sealed class PublishAccount
{
    public DateTime? LastBackgroundCheckAt { get; set; }
    public DateTime? LastDouyinPrepareAt { get; set; }
    public Guid Id { get; set; } = Guid.NewGuid();
    public string Platform { get; set; } = "";
    public string Name { get; set; } = "";
    public string? PlatformUserId { get; set; }
    public string? PlatformNickname { get; set; }
    public string? PlatformHandle { get; set; }
    public string? AvatarUrl { get; set; }
    [NotMapped] public string NicknameText => string.IsNullOrWhiteSpace(PlatformNickname) ? "未识别" : PlatformNickname;
    [NotMapped] public string HandleText => string.IsNullOrWhiteSpace(PlatformHandle) ? "未识别" : PlatformHandle;
    [NotMapped] public string? SafeAvatarUrl => IsPublicAvatar(AvatarUrl) ? AvatarUrl : null;
    public static bool IsPublicAvatar(string? value)
    {
        if (!Uri.TryCreate(value, UriKind.Absolute, out var uri) || uri.Scheme != Uri.UriSchemeHttps ||
            uri.UserInfo.Length > 0 || !uri.Host.Contains('.') || uri.IsLoopback ||
            uri.Host.EndsWith(".local", StringComparison.OrdinalIgnoreCase) || uri.Host.EndsWith(".internal", StringComparison.OrdinalIgnoreCase)) return false;
        if (System.Net.IPAddress.TryParse(uri.Host, out _)) return false;
        string[] allowed = ["douyinpic.com", "byteimg.com", "snssdk.com", "xhscdn.com", "xiaohongshu.com", "toutiaoimg.com", "bytecdn.cn"];
        return allowed.Any(domain => uri.Host.Equals(domain, StringComparison.OrdinalIgnoreCase) || uri.Host.EndsWith("." + domain, StringComparison.OrdinalIgnoreCase));
    }
    public string Stage { get; set; } = "new";
    public string Group { get; set; } = "";
    public string Note { get; set; } = "";
    public bool Paused { get; set; }
    public int? DailyLimitOverride { get; set; }
    public int? GapMinutesOverride { get; set; }
    public string? WindowsOverride { get; set; }
    public string ContentTypes { get; set; } = string.Join(',', PublishContentTypes.Names.Keys);
    public int FactoryRatio { get; set; } = 1;
    public int ArticleRatio { get; set; } = 1;
    public int ConsecutiveFailures { get; set; }
    public string LoginStatus { get; set; } = "never";
    public DateTime? LastLoginAt { get; set; }
    public DateTime? LastCheckedAt { get; set; }
    [NotMapped] public int? DailyLimit => DailyLimitOverride;
    [NotMapped] public int PublishedToday { get; set; }
    [NotMapped] public int? EffectiveDailyLimit { get; set; }
    [NotMapped] public string QuotaText => $"{PublishedToday} / {(EffectiveDailyLimit is > 0 ? EffectiveDailyLimit.ToString() : "不限")}";
    [NotMapped] public string ContentTypesText => string.Join("、", ContentTypes.Split(',', StringSplitOptions.RemoveEmptyEntries).Select(x => PublishContentTypes.Names.GetValueOrDefault(x, x)));
    [NotMapped] public string PlatformLabel => PublishPlatforms.Names[Platform];
    [NotMapped] public string StageLabel => Stage == "new" ? "白号" : "老号";
    [NotMapped] public string StatusLabel => LoginStatus switch { "ok" => "已登录", "expired" => "需重新扫码", _ => "未登录" };
}

public sealed class PublishPreferences
{
    public int DouyinGapMinutes { get; set; } = 60;
    public int LoginCheckHours { get; set; } = 24;
    public int Id { get; set; } = 1;
    public string CheckTime { get; set; } = "08:00";
    public string LastDailyCheck { get; set; } = "";
    public string Windows { get; set; } = ""; // empty means all day
    public int GapMinutes { get; set; }
    public int? DailyLimit { get; set; }
    public int AccountsPerPlatform { get; set; } = 1;
    public bool DeclareAiDouyin { get; set; } = true;
    public bool DeclareAiXiaohongshu { get; set; } = true;
    public bool DeclareAiChannels { get; set; } = true;
    public bool AutoImportEnabled { get; set; } = true;
    public bool AutoPublishEnabled { get; set; }
    public string AutoImportPlatforms { get; set; } = "douyin,xiaohongshu,channels";
    public bool InboxInitialized { get; set; }
    public string ExtraInboxPath { get; set; } = "";
    public string ExtraInboxPlatform { get; set; } = "";
    public Guid? ExtraInboxAccountId { get; set; }
    public bool ExtraInboxIsTest { get; set; }
}

public sealed class PublishInboxBaseline
{
    public string VideoPath { get; set; } = "";
    public string VideoSha256 { get; set; } = "";
}

public sealed class RetractedPublishBatch
{
    public string BatchKey { get; set; } = "";
    public DateTime WithdrawnAt { get; set; }
}

public sealed class PublishingDb(DbContextOptions<PublishingDb> options) : DbContext(options)
{
    public DbSet<PublishAccount> Accounts => Set<PublishAccount>();
    public DbSet<PublishPreferences> Preferences => Set<PublishPreferences>();
    public DbSet<PublishTask> Tasks => Set<PublishTask>();
    public DbSet<PublishInboxBaseline> InboxBaseline => Set<PublishInboxBaseline>();
    public DbSet<RetractedPublishBatch> RetractedBatches => Set<RetractedPublishBatch>();
    protected override void OnModelCreating(ModelBuilder builder)
    {
        var account = builder.Entity<PublishAccount>();
        account.ToTable("PublishAccounts");
        account.Property(a => a.Name).UseCollation("NOCASE");
        account.HasIndex(a => new { a.Platform, a.Name });
        account.HasIndex(a => new { a.Platform, a.PlatformUserId }).IsUnique().HasFilter("PlatformUserId IS NOT NULL");
        builder.Entity<PublishPreferences>().ToTable("PublishPreferences");
        builder.Entity<RetractedPublishBatch>().ToTable("RetractedPublishBatches").HasKey(b => b.BatchKey);
        var baseline = builder.Entity<PublishInboxBaseline>();
        baseline.ToTable("PublishInboxBaseline");
        baseline.Property(f => f.VideoPath).UseCollation("NOCASE");
        baseline.HasKey(f => new { f.VideoPath, f.VideoSha256 });
        var task = builder.Entity<PublishTask>();
        task.ToTable("PublishTasks");
        task.HasOne<PublishAccount>().WithMany().HasForeignKey(t => t.AccountId).OnDelete(DeleteBehavior.SetNull);
        task.HasIndex(t => new { t.Status, t.ScheduledAt });
        task.HasIndex(t => new { t.AccountId, t.PublishedAt });
    }
}
