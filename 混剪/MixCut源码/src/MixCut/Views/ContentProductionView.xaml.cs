using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using Microsoft.Win32;
using MixCut.Services.AI;
using MixCut.Services.Content;
using MixCut.Utilities;

namespace MixCut.Views;

public partial class ContentProductionView : UserControl
{
    private record Item(string Id, string Name, string Detail = "", string Color = "#475569", string? Thumbnail = null);
    private record CreativeDraft(string SourceId, string Id, bool Curated, string Review, string Text, string Action, string PreviewPath = "")
    {
        public Visibility PreviewVisibility => File.Exists(PreviewPath) ? Visibility.Visible : Visibility.Collapsed;
    }
    private record CreativeCard(string Id, string Name, string Status, string Source, string EmptyMessage, List<CreativeDraft> Drafts, string History);
    private readonly ContentBridge _bridge;
    private readonly AppSettings _feishuSettings;
    private readonly System.Windows.Threading.DispatcherTimer _feishuTimer = new() { Interval = TimeSpan.FromMinutes(1) };
    private readonly BenchmarkAnalysisService _analysis;
    private readonly UIElement _editor;
    private JsonObject _state = new();
    private JsonObject? Ref => _state["ref"] as JsonObject;
    private JsonObject? Config => _state["settings"] as JsonObject;
    private CancellationTokenSource? _operation;
    private System.Media.SoundPlayer? _voicePreviewPlayer;
    private bool _painting;
    private string? _v2Variant;
    private readonly HashSet<string> _exportRefs = new();
    private readonly List<(string Ref, string Variant, string Label)> _batchItems = new();
    private JsonArray _creativeLibrary = new();
    private bool _creativeLoaded;
    private bool _creativeFilterPainting;
    public event Action? ReferenceLibraryChanged;
    private static readonly string[] Types = ["噱头引入", "痛点", "产品方案", "效果展示", "信任背书", "价格对比", "活动福利", "行动号召", "产品定位", "产品使用教育", "过渡"];
    private static readonly string[] Stages = ["钩子", "中段", "结尾"];

    internal ContentProductionView(AppSettings settings, AIProviderManager providers, BenchmarkAnalysisService analysis, bool brandOnly = false,
        Services.Publishing.PublishQueue? publishQueue = null)
    {
        InitializeComponent();
        _feishuSettings = settings;
        _analysis = analysis;
        _bridge = brandOnly ? new(settings, providers, analysis, true) : analysis.Bridge;
        _publishQueue = publishQueue;
        UpdateWorkstationControls();
        if (!brandOnly && publishQueue != null && !AppSettings.IsColleague) InitializeMaterialVerification();
        if (brandOnly || publishQueue == null) PipelinePanel.Visibility = PipelineDivider.Visibility = PipelineSwitches.Visibility = Visibility.Collapsed;
        else ConfigurePipeline();
        _editor = Tabs;
        if (brandOnly)
        {
            ContentHeading.Text = "品牌与合规";
            OverviewCard.Visibility = HeaderActions.Visibility = Visibility.Collapsed;
            AudioControls.Visibility = Visibility.Collapsed;
            ReferencePicker.Visibility = Visibility.Collapsed;
            ProductionSettings.Visibility = Visibility.Collapsed;
            var panel = (DockPanel)Tabs.Parent;
            _editor = (UIElement)BrandTab.Content;
            BrandTab.Content = null;
            panel.Children.Remove(Tabs);
            panel.Children.Add(_editor);
        }
        Platform.ItemsSource = new[] { "", "抖音", "小红书", "视频号", "其他" };
        if (!brandOnly)
        {
            _feishuTimer.Tick += async (_, _) => await RefreshFeishuStatus();
            Loaded += async (_, _) => { _feishuTimer.Start(); await RefreshFeishuStatus(); };
            Unloaded += (_, _) => _feishuTimer.Stop();
        }
        Loaded += (_, _) =>
        {
            if (!brandOnly) Tabs.SelectedItem = CreativeEditorTab;
            if (_state.Count == 0 && _operation == null) Run(() => Request("list"));
        };
        Unloaded += (_, _) =>
        {
            _voicePreviewPlayer?.Stop();
            _voicePreviewPlayer?.Dispose();
            _voicePreviewPlayer = null;
        };
    }

    private static JsonArray ArrayOf<T>(IEnumerable<T> values) => JsonSerializer.SerializeToNode(values)!.AsArray();
    private static IEnumerable<JsonObject> Objects(JsonNode? a) => a is JsonArray list ? list.OfType<JsonObject>() : [];
    private static string S(JsonNode? n, string k) => n?[k]?.ToString() ?? "";
    private static double Num(JsonNode? n, string k) => n?[k]?.GetValue<double>() ?? 0;
    private static string Joined(JsonNode? a, string sep = "\n") => a is JsonArray list ? string.Join(sep, list.Select(x => x?.ToString())) : "";
    private static string[] Lines(string value) => value.Split(['\r', '\n'], StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
    private static string[] Words(string value) => value.Split([' ', '、', '，', ',', '\t', '\r', '\n'], StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
    private static string[] Parts(string value, int count)
    {
        var fields = value.Split(['|', '｜'], StringSplitOptions.TrimEntries);
        if (fields.Length != count || fields.Any(string.IsNullOrWhiteSpace)) throw new InvalidDataException("请检查分隔符和内容：" + value);
        return fields;
    }
    private JsonObject Request(string op)
    {
        var request = new JsonObject { ["action"] = op, ["id"] = Ref?["id"]?.DeepClone(), ["rev"] = Ref?["rev"]?.DeepClone(), ["policy_key"] = _state["policy_key"]?.DeepClone() };
        if (op == "list") AddSubmissionFilters(request);
        return request;
    }
    private void AddSubmissionFilters(JsonObject request)
    {
        request["source"] = (SubmissionSourceFilter.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "";
        request["submitter"] = SubmitterFilter.Text.Trim();
    }
    private void SubmissionFilterClick(object sender, RoutedEventArgs e) => Run(() =>
    {
        var request = Request("list");
        request.Remove("id");
        return request;
    });
    private static void OpenPath(string path)
    {
        if (!File.Exists(path) && !Directory.Exists(path)) throw new FileNotFoundException("找不到路径：" + path);
        Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
    }
    private static bool Confirm(string text) => MessageBox.Show(text, "内容生产", MessageBoxButton.OKCancel,
        MessageBoxImage.Question) == MessageBoxResult.OK;

    private void ContentTabChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!IsLoaded || !ReferenceEquals(e.Source, Tabs)) return;
        // 补素材和参考文案库不针对单条对标，隐藏「当前对标」栏，给内容留出空间。
        var pickerHidden = Tabs.SelectedItem == CreativeLibraryTab || Tabs.SelectedItem == MaterialTab || Tabs.SelectedItem == ReferenceScripts;
        ReferencePicker.Visibility = pickerHidden ? Visibility.Collapsed : Visibility.Visible;
        if (Tabs.SelectedItem == CreativeLibraryTab && !_creativeLoaded && _operation == null) RefreshCreativeLibrary();
        if (Tabs.SelectedItem == ReferenceScripts && !_reflibLoaded && _operation == null) ReflibAction("v2-reflib-status");
    }

    private void PaintCreativeLibrary(JsonArray entries)
    {
        _creativeLibrary = (JsonArray)entries.DeepClone();
        var selectedSource = CreativeSourceFilter.SelectedValue as string ?? "";
        _creativeFilterPainting = true;
        try
        {
            CreativeSourceFilter.ItemsSource = new[] { new Item("", "全部来源") }.Concat(Objects(entries).Select(r => new Item(S(r, "id"), S(r, "title")))).ToList();
            CreativeSourceFilter.SelectedValue = selectedSource;
            if (CreativeSourceFilter.SelectedIndex < 0) CreativeSourceFilter.SelectedIndex = 0;
        }
        finally { _creativeFilterPainting = false; }
        var filter = (CreativeFilter.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "all";
        var cards = Objects(entries).OrderByDescending(r => Objects(r["variants"]).Any() || Objects(r["curated_scripts"]).Any())
            .ThenByDescending(r => S(r, "source_status") == "已提供").Select(r =>
        {
            var variants = Objects(r["variants"]).ToList();
            var drafts = variants.Select((v, i) => new CreativeDraft(S(r, "id"), S(v, "id"), false, S(v, "effective_review_level"),
                $"变体 {i + 1} · 审核：{RiskLabel(S(v, "effective_review_level"))} · 独立质检：{(string.IsNullOrEmpty(S(v, "effective_quality_status")) ? "待人工审阅" : S(v, "effective_quality_status"))}\n{Joined(v["title_lines"])}\n{Joined(v["lines"])}\n画面建议：\n{Joined(v["shots"])}", "打开此稿编辑与制作")).ToList();
            var curated = Objects(r["curated_scripts"]).ToList();
            drafts.AddRange(curated.Select(d => new CreativeDraft(S(r, "id"), S(d, "id"), true, "未审核",
                $"已整理稿 · {S(d, "status")} · 当前复审：未审核\n{Joined(d["title_lines"])}\n{Joined(d["lines"])}\n画面建议：\n{Joined(d["shots"])}\n{S(d, "review_note")}\n{S(d, "preview_note")}", "复审此稿并打开编辑", S(d, "preview_file"))));
            if (filter != "all") drafts = drafts.Where(d => filter switch
            {
                "curated" => d.Curated,
                "pending" => d.Review is not ("pass" or "warn" or "block"),
                _ => !d.Curated && d.Review == filter
            }).ToList();
            var history = Objects(r["history"]).ToList();
            var historyText = history.Count > 0 ? "\n历史审批稿（可在脚本审批中继续编辑）\n" + string.Join("\n", history.Select(d => $"{S(d, "id")}　{S(d, "text")}")) : "";
            var source = S(r, "source_text");
            var scope = S(r, "scope_status") switch { "异业" => "异业已排除", "食品用途待核" => "食品用途待核", _ => "" };
            var scopeNote = scope.Length > 0 ? $"　{scope}：{S(r, "scope_reason")}（不参与自动裂变）" : "";
            var referenceKind = S(r, "reference_kind");
            var referenceNote = referenceKind.Length > 0 ? $"　原片片型：{referenceKind}" : "";
            return new CreativeCard(S(r, "id"), S(r, "title"), $"原文：{S(r, "source_status")}{referenceNote}　输出片型：{S(r, "kind")}　变体：{variants.Count} 条　已整理稿：{curated.Count} 条{scopeNote}", source.Length > 0 ? source : "暂无原文，请打开此来源提取或填写。", drafts.Count == 0 ? "暂无变体" : "", drafts, historyText);
        }).Where(c => (filter == "all" || c.Drafts.Count > 0) && (selectedSource.Length == 0 || c.Id == selectedSource)).ToList();
        CreativeSources.ItemsSource = cards;
        var ready = Objects(entries).Count(r => S(r, "source_status") == "已提供");
        var unverified = Objects(entries).Count(r => S(r, "source_status") == "待核转写");
        var missing = Objects(entries).Count(r => S(r, "source_status") == "缺原文");
        var suspicious = Objects(entries).Count(r => S(r, "source_status") == "疑似幻觉");
        var screenText = Objects(entries).Count(r => S(r, "source_status") is "画面固定文字" or "画面字幕");
        var silent = Objects(entries).Count(r => S(r, "source_status") == "纯画面");
        var done = Objects(entries).Count(r => Objects(r["variants"]).Any());
        var variantCount = Objects(entries).Sum(r => Objects(r["variants"]).Count());
        var curatedCount = Objects(entries).Sum(r => Objects(r["curated_scripts"]).Count());
        CreativeSummary.Text = $"共 {entries.Count} 条来源 · 已提供原文 {ready} 条 · 待核转写 {unverified} 条 · 已核对画面文字 {screenText} 条 · 纯画面 {silent} 条 · 缺原文 {missing} 条 · 疑似识别问题 {suspicious} 条 · 已生成 {done} 个来源 / {variantCount} 稿 · 已整理 {curatedCount} 稿" + (filter == "all" ? "" : $" · 当前筛选 {cards.Count} 个来源");
        _creativeLoaded = true;
    }

    private async void RefreshCreativeLibrary()
    {
        if (_operation != null) { _creativeLoaded = false; return; }
        using var token = new CancellationTokenSource(); _operation = token;
        try
        {
            CreativeBatch.IsEnabled = false; Stop.IsEnabled = true; Status.Text = "正在汇总全部原文与变体…";
            var result = await _bridge.RunAsync(new JsonObject { ["action"] = "creative-library" }, m => Status.Text = m, token.Token);
            PaintCreativeLibrary(result["v2_library"] as JsonArray ?? new JsonArray()); Status.Text = "已完成";
        }
        catch (OperationCanceledException) { Status.Text = "已取消"; }
        catch (Exception ex) { _creativeLoaded = false; Status.Text = ex.Message; }
        finally { _operation = null; Stop.IsEnabled = false; CreativeBatch.IsEnabled = true; }
    }

    private void RefreshCreativeLibraryClick(object sender, RoutedEventArgs e) => RefreshCreativeLibrary();
    private void CreativeFilterChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_creativeFilterPainting && IsLoaded && _creativeLoaded) PaintCreativeLibrary(_creativeLibrary);
    }

    internal static object VerifyCreativeControls(JsonArray entries)
    {
        var analysis = new BenchmarkAnalysisService(null!, null!, null!, null!, null!);
        var view = new ContentProductionView(null!, null!, analysis);
        view._state = new JsonObject { ["diagnostic"] = true };
        var window = new Window { Content = view, ShowInTaskbar = false, Width = 800, Height = 600, Left = -32000, Top = -32000 };
        try
        {
            window.Show();
            view.PaintCreativeLibrary(entries);
            var all = ((IEnumerable<CreativeCard>)view.CreativeSources.ItemsSource).ToList();
            var sample = all.OrderByDescending(c => c.Drafts.Count).FirstOrDefault(c => c.Drafts.Count > 0);
            view.CreativeSourceFilter.SelectedValue = sample?.Id;
            var single = ((IEnumerable<CreativeCard>)view.CreativeSources.ItemsSource).ToList();
            view.CreativeSourceFilter.SelectedIndex = 0;
            var restored = ((IEnumerable<CreativeCard>)view.CreativeSources.ItemsSource).ToList();
            return new { defaultFilter = "全部来源", allSources = all.Count, allDrafts = all.Sum(c => c.Drafts.Count), singleSources = single.Count, singleSourceId = single.FirstOrDefault()?.Id, singleDrafts = single.Sum(c => c.Drafts.Count),
                restoredSources = restored.Count, sampleSourceId = sample?.Id, sampleDraftId = sample?.Drafts.FirstOrDefault()?.Id,
                sampleDraftSourceId = sample?.Drafts.FirstOrDefault()?.SourceId,
                selectedDraftIds = single.SelectMany(c => c.Drafts.Select(d => d.Id)).ToArray() };
        }
        finally { window.Close(); }
    }

    private void OpenCreativeSourceClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string id } || _operation != null) return;
        _v2Variant = null;
        Run(() => new JsonObject { ["action"] = "list", ["id"] = id }, _ => Tabs.SelectedItem = CreativeEditorTab);
    }

    private void OpenCreativeDraftClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: CreativeDraft draft } || _operation != null) return;
        if (!draft.Curated)
        {
            _v2Variant = draft.Id;
            Run(() => new JsonObject { ["action"] = "list", ["id"] = draft.SourceId }, _ => Tabs.SelectedItem = CreativeEditorTab);
            return;
        }
        var row = Objects(_creativeLibrary).FirstOrDefault(x => S(x, "id") == draft.SourceId);
        if (row == null) { Status.Text = "来源已变化，请刷新后重试"; return; }
        Run(() => new JsonObject { ["action"] = "creative-import-curated", ["id"] = draft.SourceId, ["rev"] = row["rev"]?.DeepClone(), ["curated_id"] = draft.Id }, result =>
        {
            _v2Variant = S(result, "variant_id");
            Paint();
            Tabs.SelectedItem = CreativeEditorTab;
        });
    }
    private void OpenCreativePreviewClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string path }) return;
        try { OpenPath(path); } catch (Exception ex) { Status.Text = ex.Message; }
    }

    private async void CreativeTranscribeClick(object sender, RoutedEventArgs e)
    {
        if (_operation != null) return;
        using var token = new CancellationTokenSource(); _operation = token;
        var messages = new List<string>();
        try
        {
            _editor.IsEnabled = false; Library.IsEnabled = false; Stop.IsEnabled = true;
            var rows = Objects(_creativeLibrary).ToList();
            for (var i = 0; i < rows.Count; i++)
            {
                token.Token.ThrowIfCancellationRequested();
                var row = rows[i]; var name = S(row, "title");
                var skip = CreativeBatchPolicy.TranscribeSkipReason(S(row, "source_status"));
                if (skip != null) { messages.Add($"{name}：{skip}"); continue; }
                Status.Text = $"正在提取 {i + 1}/{rows.Count}：{name}";
                try
                {
                    var request = new JsonObject { ["action"] = "creative-extract-source", ["id"] = S(row, "id"), ["rev"] = row["rev"]?.DeepClone() };
                    var result = await _bridge.RunAsync(request, m => Status.Text = $"{i + 1}/{rows.Count} {name}：{m}", token.Token);
                    messages.Add($"{name}：" + (S(result, "batch_status") switch { "extracted_audio" => "已提取口播，待核对原片", "extracted_subtitles" => "已读取字幕，待核对原片", "needs_screen_review" => "无音轨或外挂字幕，请查看画面文字候选或标记纯画面", _ => "已有原文，保留" }));
                }
                catch (OperationCanceledException) { throw; }
                catch (Exception ex) { messages.Add($"{name}：未完成，{ex.Message}"); }
                CreativeBatchReport.Visibility = Visibility.Visible; CreativeBatchReport.Text = string.Join("\n", messages);
            }
            Status.Text = "逐条提取完成";
        }
        catch (OperationCanceledException) { Status.Text = "已取消；完成的来源已保存"; }
        catch (Exception ex) { Status.Text = ex.Message; }
        finally
        {
            CreativeBatchReport.Visibility = Visibility.Visible; CreativeBatchReport.Text = string.Join("\n", messages);
            _operation = null; Stop.IsEnabled = false; _editor.IsEnabled = true; Library.IsEnabled = true; _creativeLoaded = false;
            RefreshCreativeLibrary();
        }
    }

    private async void CreativeOcrClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string id } || _operation != null) return;
        using var token = new CancellationTokenSource(); _operation = token;
        try
        {
            _editor.IsEnabled = false; Stop.IsEnabled = true; Status.Text = "正在读取画面文字候选…";
            var result = await _bridge.RunAsync(new JsonObject { ["action"] = "creative-ocr-candidates", ["id"] = id }, m => Status.Text = m, token.Token);
            var lines = Objects(result["ocr_candidates"]).Select(x => $"{S(x, "seconds")} 秒：{Joined(x["text"], " ")}").ToArray();
            CreativeBatchReport.Visibility = Visibility.Visible;
            CreativeBatchReport.Text = S(result, "message") + "\n" + (lines.Length == 0 ? "暂无候选，请对照原片确认是否纯画面。" : string.Join("\n", lines));
            Status.Text = "候选仅供对照原片，尚未写入原文";
        }
        catch (OperationCanceledException) { Status.Text = "已取消"; }
        catch (Exception ex) { Status.Text = ex.Message; }
        finally { _operation = null; Stop.IsEnabled = false; _editor.IsEnabled = true; }
    }

    private async void CreativeBatchClick(object sender, RoutedEventArgs e)
    {
        if (_operation != null) return;
        using var token = new CancellationTokenSource(); _operation = token;
        var messages = new List<string>();
        try
        {
            _editor.IsEnabled = false; Library.IsEnabled = false; Stop.IsEnabled = true;
            var rows = Objects(_creativeLibrary).ToList();
            var count = int.Parse(((ComboBoxItem)CreativeCount.SelectedItem).Content.ToString()!);
            for (var i = 0; i < rows.Count; i++)
            {
                token.Token.ThrowIfCancellationRequested();
                var row = rows[i]; var name = S(row, "title");
                var kind = S(row, "kind");
                var scope = S(row, "scope_status");
                var skip = scope is "异业" or "食品用途待核" ? $"{scope}：{S(row, "scope_reason")}" : CreativeBatchPolicy.SkipReason(Objects(row["variants"]).Any(), S(row, "source_status"), kind);
                if (skip != null) { messages.Add($"{name}：{skip}"); continue; }
                Status.Text = $"正在处理 {i + 1}/{rows.Count}：{name}";
                try
                {
                    var request = new JsonObject { ["action"] = "creative-append", ["id"] = S(row, "id"), ["rev"] = row["rev"]?.DeepClone(), ["kind"] = kind, ["count"] = count };
                    var result = await _bridge.RunAsync(request, m => Status.Text = $"{i + 1}/{rows.Count} {name}：{m}", token.Token);
                    var outcome = S(result, "batch_status");
                    var detail = S(result, "message");
                    messages.Add($"{name}：{(detail.Length > 0 ? detail : outcome == "generated" ? "已生成并复审" : outcome == "partial" ? "部分生成，已保存；请查看并重试" : "已有变体，保留")}");
                }
                catch (OperationCanceledException) { throw; }
                catch (Exception ex) { messages.Add($"{name}：未完成，{ex.Message}"); }
                CreativeBatchReport.Visibility = Visibility.Visible; CreativeBatchReport.Text = string.Join("\n", messages);
            }
            Status.Text = "逐条处理完成";
        }
        catch (OperationCanceledException) { Status.Text = "已取消；完成的来源已保存"; }
        catch (Exception ex) { Status.Text = ex.Message; }
        finally
        {
            CreativeBatchReport.Visibility = Visibility.Visible; CreativeBatchReport.Text = string.Join("\n", messages);
            _operation = null; Stop.IsEnabled = false; _editor.IsEnabled = true; Library.IsEnabled = true; _creativeLoaded = false;
            RefreshCreativeLibrary();
        }
    }
    private bool CanReplaceStructure() => true;

    private async void Run(Func<JsonObject> build, Action<JsonObject>? completed = null)
    {
        if (_operation != null) return;
        using var token = new CancellationTokenSource();
        _operation = token;
        try
        {
            var request = build();
            _editor.IsEnabled = false; Library.IsEnabled = false; Stop.IsEnabled = true; Status.Text = "正在处理…";
            void Progress(string message) => Status.Text = message;
            var result = request["action"]?.ToString() == "extract"
                ? await _analysis.ExtractTemplateAsync(S(request, "id"), request["rev"]!.GetValue<int>(), request["subtitle"]?.ToString(), Progress, token.Token)
                : await _bridge.RunAsync(request, Progress, token.Token);
            if (request["action"]?.ToString() is "local-test" or "test" or "v2-voice-preview")
            {
                Status.Text = "已完成";
                completed?.Invoke(result);
                return;
            }
            var referenceCount = (_state["library"] as JsonArray)?.Count ?? 0;
            if (request["action"]?.ToString() != "list" &&
                (((SubmissionSourceFilter.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "").Length > 0 || SubmitterFilter.Text.Trim().Length > 0))
            {
                var filtered = new JsonObject { ["action"] = "list", ["id"] = result["ref"]?["id"]?.DeepClone() };
                AddSubmissionFilters(filtered);
                var filteredResult = await _bridge.RunAsync(filtered, Progress, token.Token);
                result["library"] = filteredResult["library"]?.DeepClone();
            }
            _state = result;
            Paint();
            _creativeLoaded = false;
            if (request["action"]?.ToString() is "import" or "fetch" && referenceCount != (_state["library"] as JsonArray)?.Count)
                ReferenceLibraryChanged?.Invoke();
            Status.Text = "已完成";
            if (result["results"] is JsonArray outcomes)
                ImportResults.Text = string.Join("\n", Objects(outcomes).Select(o => $"{S(o, "status")}　{S(o, "url")}　{S(o, "reason")}"));
            if (result["message"] is { } msg) Status.Text = msg.ToString();
            if (request["action"]?.ToString() is "v2-generate" or "v2-edit" or "creative-append" or "creative-import-curated")
            {
                var checks = Objects(_state["ref"]?["v2"]?["variants"]).Select(v => S(v["review"], "level")).ToList();
                var warn = checks.Count(x => x == "warn");
                var block = checks.Count(x => x == "block");
                if (warn > 0 || block > 0)
                    Status.Text += $"　复审：{warn} 条提醒需人工检查，{block} 条禁止制作。";
            }
            if (result["folder"] is { } folder) { Status.Text = "已保存到 " + folder; OpenPath(folder.ToString()); }
            completed?.Invoke(result);
        }
        catch (OperationCanceledException) { Status.Text = "已取消。刷新可查看已经保存的进度。"; }
        catch (Exception ex) { Status.Text = ex.Message;  }
        finally { _operation = null; Stop.IsEnabled = false; _editor.IsEnabled = true; Library.IsEnabled = true; }
    }

    private void Paint()
    {
        _painting = true;
        try
        {
            var list = Objects(_state["library"]).Select(r => new Item(S(r, "id"), $"{S(r, "title")}　来源：{S(r, "submission_source")}　提交人：{S(r, "submitter")}　{S(r, "stage")}　{S(r, "platform")}　{S(r, "status")}" +
                (S(r, "likes").Length > 0 ? "　赞 " + S(r, "likes") : "") + (S(r, "has_template") == "1" ? "　有模板" : "　待提取"), Thumbnail: S(r, "thumbnail"))).ToList();
            Library.ItemsSource = list; Library.SelectedItem = list.FirstOrDefault(x => x.Id == S(Ref, "id"));
            var selected = Ref;
            ReferenceInfo.Text = selected == null ? $"对标库共 {list.Count} 条，可拖入本地视频或粘贴分享链接。" :
                $"{S(selected, "title")}\n来源：{(S(selected, "submission_source").Length > 0 ? S(selected, "submission_source") : "MixCut")}　提交人：{S(selected, "submitter")}\n{S(selected["meta"], "platform")}　{Num(selected, "duration"):0.0} 秒　点赞 {S(selected["meta"], "likes")}　{S(selected, "status")}\n{S(selected["meta"], "source_url")}";
            Thumbnail.Source = null;
            if (File.Exists(S(selected, "thumbnail")))
            {
                var img = new BitmapImage(); img.BeginInit(); img.CacheOption = BitmapCacheOption.OnLoad;
                img.UriSource = new Uri(S(selected, "thumbnail")); img.EndInit(); img.Freeze(); Thumbnail.Source = img;
            }
            var t = selected?["template"];
            TemplateName.Text = S(t, "name"); HookPattern.Text = S(t, "hook"); EndingPattern.Text = S(t, "ending");
            Summary.Text = S(t, "summary"); Rhythm.Text = S(t, "rhythm");
            Presenter.IsChecked = t?["has_presenter"]?.GetValue<bool>();
            ShotEvidence.Text = string.Join("\n", Objects(selected?["shots"]).Select(s =>
                $"{Num(s,"start"):0.00}–{Num(s,"end"):0.00} 秒　{S(s,"type")}　{S(s,"text")}　{S(s,"visual")}"));
            EvidenceSource.Text = selected?["shots"] is JsonArray shots
                ? $"{shots.Count} 个镜头，平均 {Num(t,"avg_shot_seconds"):0.00} 秒　{S(selected,"transcript_source")}　{S(selected,"visual_source")}"
                : "";
            HookEnd.Maximum = EndingStart.Maximum = Math.Max(.1, Num(selected, "duration"));
            HookEnd.Value = Num(t, "hook_end"); EndingStart.Value = Num(t, "ending_start");
            Units.Text = string.Join("\n", Objects(t?["units"]).Select(u => $"{S(u, "purpose")} | {S(u, "visual")} | {S(u, "pattern")} | {S(u, "weight")}"));
            ShowBounds();
            var cfg = Config!; var b = cfg["brand"];
            WritingProvider.SelectedIndex = S(cfg, "writing_provider") == "configured" ? 1 : 0;
            FilmMusic.IsChecked = cfg["bgm_enabled"]?.GetValue<bool>() ?? true;
            FilmEffects.IsChecked = cfg["sound_effects_enabled"]?.GetValue<bool>() ?? true;
            FilmEffects.Content = FilmEffects.IsChecked == true ? "特效音：有" : "特效音：无";
            VoicePreviews.ItemsSource = Objects(_state["voices"]).Select(v =>
                new Item(S(v, "name"), $"试听 {S(v, "name")} · {S(v, "version")}")).ToList();
            V2Voice.ItemsSource = Objects(_state["voices"]).Select(v => S(v, "name")).ToArray();
            VoiceError.Text = S(_state, "voice_error");
            BrandName.Text = S(b, "name"); Selling.Text = Joined(b?["selling_points"]); Proof.Text = Joined(b?["proof_points"]);
            Audience.Text = Joined(b?["audience"]); Ctas.Text = Joined(b?["call_to_action"]); Notes.Text = S(b, "forbidden_notes");
            EnabledBrand.IsChecked = cfg["enabled"]?.GetValue<bool>() == true;
            Dictionary.Text = string.Join("\n", Objects(cfg["rules"]?["categories"]).Select(c => $"{S(c, "level")} | {S(c, "name")} | {Joined(c["words"], " ")}"));
            Mapping.Text = string.Join("\n", cfg["mapping"]!.AsObject().Select(p => $"{p.Key} | {Joined(p.Value?["folders"], "、")} | {Joined(p.Value?["types"], "、")}"));
            Threshold.Text = S(cfg, "threshold"); Voices.Text = Joined(cfg["voices"], "、");
            var v2 = selected?["v2"];
            V2Stage.Items.Clear();
            foreach (var stage in Objects(_state["script_stages"]))
                V2Stage.Items.Add(new ComboBoxItem { Content = S(stage, "name"), Tag = S(stage, "id") });
            V2Stage.SelectedValue = S(v2, "stage");
            var reflibStage = (ReflibStage.SelectedItem as ComboBoxItem)?.Tag?.ToString();
            ReflibStage.Items.Clear();
            foreach (var stage in Objects(_state["script_stages"]))
                if (S(stage, "id") != "none") ReflibStage.Items.Add(new ComboBoxItem { Content = S(stage, "name"), Tag = S(stage, "id") });
            if (reflibStage != null) ReflibStage.SelectedValue = reflibStage;
            if (ReflibStage.SelectedIndex < 0 && ReflibStage.Items.Count > 0) ReflibStage.SelectedIndex = 0;
            var stageName = (V2Stage.SelectedItem as ComboBoxItem)?.Content?.ToString() ?? "";
            V2Detection.Text = "环节判断：" + stageName + "　" + S(v2, "stage_reason");
            V2Transcript.Text = string.Join("\n", Objects(selected?["cues"]).Select(c => S(c, "text")));
            V2Source.Text = S(v2, "source_text");
            if (V2Source.Text.Length == 0) V2Source.Text = S(selected, "screen_text") is { Length: > 0 } screen ? screen : string.Join("\n", Objects(selected?["cues"]).Select(c => S(c, "text")));
            V2SourceConfirmed.IsChecked = false;
            var vk = S(v2, "kind");
            if (vk.Length > 0) V2Kind.SelectedIndex = vk == "fixed" ? 3 : vk == "subtitles" ? 2 : 1; else V2Kind.SelectedIndex = 0;
            var variants = Objects(v2?["variants"]).ToList();
            if (!variants.Any(v => S(v, "id") == _v2Variant)) _v2Variant = variants.Select(v => S(v, "id")).FirstOrDefault();
            var vi = variants.Select((v, i) => new Item(S(v, "id"), $"稿件 {i + 1}　{S(v, "status")}　{S(v, "angle_type")} / {S(v, "hook_type")} / {S(v, "object")}　{S(v, "estimated_seconds")}秒　{RiskLabel(S(v["review"], "level"))}　飞书：{FeishuReviewState.Badge(v)}", Joined(v["lines"]))).ToList();
            V2Variants.ItemsSource = vi; V2Variants.SelectedItem = vi.FirstOrDefault(v => v.Id == _v2Variant); ShowV2();
        }
        finally { _painting = false; }
    }

    private static string RiskLabel(string level) => level switch { "block" => "禁止制作", "warn" => "提醒，需人工检查", "pass" => "通过", "需复审" => "需复审", _ => "未审核" };
    private static string ReviewText(JsonNode? review)
    {
        if (review == null) return "";
        var lines = new List<string> { "合规结果　" + RiskLabel(S(review, "level")) };
        lines.AddRange(Objects(review["local"]).Select(h => $"词库 · {S(h, "category")} · 第 {Num(h, "position") + 1:0} 字「{S(h, "quote")}」{S(h, "reason")}　{S(h, "suggestion")}"));
        lines.AddRange(Objects(review["ai"]?["issues"]).Select(h => $"AI ·「{S(h, "quote")}」{S(h, "reason")}　{S(h, "suggestion")}"));
        return string.Join("\n", lines);
    }
    private void ShowBounds()
    {
        if (BoundaryLabel == null || Original == null) return;
        double a = HookEnd.Value, b = EndingStart.Value, d = Num(Ref, "duration");
        BoundaryLabel.Text = $"钩子 {a:0.00} 秒　中段 {b-a:0.00} 秒　结尾 {d-b:0.00} 秒";
        HookWidth.Width = new GridLength(Math.Max(.001, a), GridUnitType.Star);
        MiddleWidth.Width = new GridLength(Math.Max(.001, b-a), GridUnitType.Star);
        EndingWidth.Width = new GridLength(Math.Max(.001, d-b), GridUnitType.Star);
        var bounds = new[] { 0, a, b, d };
        Original.Text = string.Join("\n", Enumerable.Range(0, 3).Select(i =>
            $"{Stages[i]} {bounds[i]:0.00}–{bounds[i+1]:0.00} 秒　" + string.Concat(Objects(Ref?["cues"]).Select(c =>
            {
                var start = Num(c, "start"); var end = Num(c, "end"); var runes = S(c, "text").EnumerateRunes().ToArray();
                if (end <= start || start >= bounds[i+1] || end <= bounds[i]) return "";
                int At(double sec) => Math.Clamp((int)Math.Ceiling((sec-start)/(end-start)*runes.Length-.5), 0, runes.Length);
                return string.Concat(runes[At(bounds[i])..At(bounds[i+1])]);
            }))));
    }
    private void DragBoundary(object sender, System.Windows.Controls.Primitives.DragDeltaEventArgs e)
    {
        if (TimelineBar.ActualWidth <= 0) return;
        var slider = ReferenceEquals(sender, HookBoundary) ? HookEnd : EndingStart;
        slider.Value += e.HorizontalChange / TimelineBar.ActualWidth * Num(Ref, "duration");
    }
    private void BoundaryChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_painting || Ref?["template"] == null) return;
        var duration = Num(Ref, "duration");
        var gap = Math.Min(.02, duration / 6);
        if (sender == HookEnd) HookEnd.Value = Math.Clamp(HookEnd.Value, gap, Math.Max(gap, EndingStart.Value - gap));
        else EndingStart.Value = Math.Clamp(EndingStart.Value, Math.Min(duration - gap, HookEnd.Value + gap), duration - gap);
        ShowBounds();
    }
    private JsonObject? CurrentV2 => Objects(Ref?["v2"]?["variants"]).FirstOrDefault(v => S(v, "id") == _v2Variant);
    internal static string V2FileLine(JsonNode f)
    {
        if (f["segments"] is JsonArray segments)
            return string.Join(" || ", Objects(segments).Select(V2FileLine));
        if (S(f, "file").Length == 0) return "-";
        var fields = new List<string> { S(f, "file"), f["source_start"]?.ToString() ?? "0" };
        if (f["crop"] != null || f["fit"] != null || f["weight"] != null || f["label"] != null)
            fields.Add(Joined(f["crop"], ","));
        if (f["fit"] != null || f["weight"] != null || f["label"] != null) fields.Add(S(f, "fit"));
        if (f["weight"] != null || f["label"] != null) fields.Add(S(f, "weight"));
        if (f["label"] != null) fields.Add(S(f, "label"));
        return string.Join(" | ", fields);
    }
    private void ShowV2()
    {
        var v = CurrentV2;
        V2Voice.Text = VoiceChoice(v); V2Focus.Text = S(v, "focus");
        ShowVoiceRotation();
        V2Files.Text = string.Join("\n", Objects(v?["shot_files"]).Select(f => V2FileLine(f)));
        V2RenderResult.Text = v?["last_render"] == null ? "" : "上次成片：" + S(v["last_render"], "file") + "　实际 " + S(v["last_render"], "seconds") + " 秒\n" + string.Join("\n", Objects(v["last_render"]?["shots"]).Select((shot, i) => $"{i + 1}. {S(shot, "cue")}　{S(shot, "file")}　起点 {S(shot, "start")} 秒　时长 {S(shot, "length")} 秒"));
        V2Titles.Text = Joined(v?["title_lines"]); V2Lines.Text = Joined(v?["lines"]); V2Shots.Text = Joined(v?["shots"]);
        V2PublishTitle.Text = S(v?["publish_text"], "title"); V2PublishDescription.Text = S(v?["publish_text"], "description");
        V2PublishTags.Text = Joined(v?["publish_text"]?["hashtags"]);
        V2Output.Text = v == null ? "" : "顶部标题\n" + Joined(v["title_lines"]) + "\n\n" +
            (S(Ref?["v2"], "kind") == "fixed" ? "固定标题，无口播" : "逐屏正文\n" + Joined(v["lines"])) +
            "\n\n配画面建议\n" + string.Join("\n", (v["shots"] as JsonArray ?? new JsonArray()).Select((x, i) => $"{i + 1}. {x}")) +
            "\n\n" + S(v, "length_note") + "\n参考开场：" + S(v, "source_hook") + "\n创作说明：" + S(v, "hook_reason") + "\n预计 " + S(v, "estimated_seconds") + " 秒（" + S(v, "estimate_basis") + "）\n\n" + ReviewText(v["review"]);
        if (S(v, "ending_issue") is { Length: > 0 } issue) V2Output.Text += "\n" + issue;
        if (S(v?["publish_text_pending"], "error") is { Length: > 0 } pendingCopy) V2Output.Text += "\n" + pendingCopy;
    }
    private string VoiceChoice(JsonNode? variant)
    {
        var names = Objects(_state["voices"]).Select(v => S(v, "name")).ToArray();
        var selected = S(variant, "voice");
        return names.Contains(selected) ? selected : names.FirstOrDefault() ?? "";
    }

    private void ShowVoiceRotation()
    {
        var rotation = _state["voice_rotation"];
        var cycle = Joined(rotation?["cycle"], " → ");
        var automatic = cycle.Length > 0 && S(Ref?["v2"], "kind") == "spoken";
        RotationOrder.Text = cycle;
        RotationOrder.Visibility = cycle.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        Voices.Visibility = Visibility.Visible;
        NextVoice.Text = "按成片顺序轮换，下一条新片用" + S(rotation, "next_voice");
        NextVoice.Visibility = automatic ? Visibility.Visible : Visibility.Collapsed;
        V2Voice.Visibility = automatic ? Visibility.Collapsed : Visibility.Visible;
    }
    private async Task RefreshFeishuStatus()
    {
        try
        {
            var result = await FeishuNativeBridge.RunAsync(_feishuSettings, new JsonObject { ["action"]="v2-feishu-status" }, CancellationToken.None);
            FeishuStatusText.Text = S(result,"message");
            FeishuConflicts.ItemsSource = FeishuReviewState.Conflicts(result);
            // Apply withdrawals and refresh badges without changing edits to other drafts.
            var draftArray=Ref?["v2"]?["variants"] as JsonArray;
            var variants=Objects(draftArray).ToList();
            var jobs=Objects(result["jobs"]).Where(x=>S(x,"ref_id")==S(Ref,"id")).ToDictionary(x=>S(x,"draft_id"));
            var withdrawn=variants.Where(v=>jobs.TryGetValue(S(v,"id"),out var job)
                && S(job,"state") is "待回填放弃" or "已放弃").ToList();
            var selectionWithdrawn=withdrawn.Any(v=>S(v,"id")==_v2Variant);
            foreach(var item in withdrawn)
            {
                draftArray?.Remove(item);
                variants.Remove(item);
            }
            if (selectionWithdrawn) _v2Variant="";
            foreach(var variant in variants)
            {
                if (jobs.TryGetValue(S(variant,"id"),out var job))
                { variant["feishu_status"]=S(job,"state");variant["feishu_message"]=S(job,"error"); }
                else { variant.Remove("feishu_status");variant.Remove("feishu_message"); }
            }
            if (variants.Count>0 || withdrawn.Count>0)
            {
                var painting=_painting;_painting=true;
                try
                {
                    var items=variants.Select((v,i)=>new Item(S(v,"id"),$"稿件 {i+1}　{S(v,"status")}　{S(v,"angle_type")} / {S(v,"hook_type")} / {S(v,"object")}　{S(v,"estimated_seconds")}秒　{RiskLabel(S(v["review"],"level"))}　飞书：{FeishuReviewState.Badge(v)}",Joined(v["lines"]))).ToList();
                    V2Variants.ItemsSource=items;V2Variants.SelectedItem=items.FirstOrDefault(v=>v.Id==_v2Variant);
                    if (selectionWithdrawn) ShowV2();
                }
                finally { _painting=painting; }
            }
        }
        catch (Exception) { FeishuStatusText.Text = "飞书状态暂不可用，请检查配置或稍后重试。"; }
    }
    private void UpdateWorkstationControls()
    {
        var colleague = AppSettings.IsColleague;
        var supervisorControls = colleague ? Visibility.Collapsed : Visibility.Visible;
        AutoPublish.Visibility = PublishHandoff.Visibility = FeishuPushMultiple.Visibility = ReferenceScripts.Visibility = supervisorControls;
        FeishuSubmitDraft.Visibility = colleague ? Visibility.Visible : Visibility.Collapsed;
        PipelinePause.Content = colleague ? "暂停自动出片" : "暂停两项";
    }

    private void FeishuSettingsClick(object sender,RoutedEventArgs e)
    {
        new FeishuSettingsWindow(_feishuSettings) { Owner=Window.GetWindow(this) }.ShowDialog();
        UpdateWorkstationControls();
    }

    private void FeishuSubmitDraftClick(object sender, RoutedEventArgs e)
    {
        var dialog = new Window { Title = "上传工厂口播", Width = 640, Height = 520,
            Owner = Window.GetWindow(this), WindowStartupLocation = WindowStartupLocation.CenterOwner };
        var panel = new DockPanel { Margin = new Thickness(16) };
        var header = new StackPanel();
        var title = new TextBox { Margin = new Thickness(0, 5, 0, 12) };
        header.Children.Add(new TextBlock { Text = "标题" });
        header.Children.Add(title);
        header.Children.Add(new TextBlock { Text = "正文", Margin = new Thickness(0, 0, 0, 5) });
        DockPanel.SetDock(header, Dock.Top);
        panel.Children.Add(header);
        var footer = new StackPanel { Margin = new Thickness(0, 12, 0, 0) };
        var feedback = new TextBlock { TextWrapping = TextWrapping.Wrap };
        var buttons = new WrapPanel { Margin = new Thickness(0, 8, 0, 0) };
        var import = new Button { Content = "导入 UTF-8 文本", Padding = new Thickness(12, 5, 12, 5) };
        var upload = new Button { Content = "检查并上传飞书", Padding = new Thickness(12, 5, 12, 5) };
        buttons.Children.Add(import);
        buttons.Children.Add(upload);
        footer.Children.Add(feedback);
        footer.Children.Add(buttons);
        DockPanel.SetDock(footer, Dock.Bottom);
        panel.Children.Add(footer);
        var body = new TextBox { AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        panel.Children.Add(body);
        dialog.Content = panel;
        import.Click += async (_, _) =>
        {
            var picker = new OpenFileDialog { Filter = "文本文件 (*.txt;*.md)|*.txt;*.md" };
            if (picker.ShowDialog(dialog) != true) return;
            try
            {
                body.Text = await File.ReadAllTextAsync(picker.FileName, new UTF8Encoding(false, true));
                if (string.IsNullOrWhiteSpace(title.Text)) title.Text = Path.GetFileNameWithoutExtension(picker.FileName);
            }
            catch (Exception ex) { feedback.Text = ex.Message; }
        };
        upload.Click += async (_, _) =>
        {
            if (string.IsNullOrWhiteSpace(title.Text) || string.IsNullOrWhiteSpace(body.Text))
            {
                feedback.Text = "请填写标题和正文。";
                return;
            }
            upload.IsEnabled = import.IsEnabled = false;
            try
            {
                var result = await FeishuNativeBridge.RunAsync(_feishuSettings, new JsonObject {
                    ["action"] = "v2-feishu-submit", ["title"] = title.Text.Trim(), ["body"] = body.Text.Trim()
                }, CancellationToken.None);
                feedback.Text = S(result, "message");
                if (result["ok"]?.GetValue<bool>() == true)
                {
                    FeishuStatusText.Text = feedback.Text;
                    dialog.Close();
                }
            }
            catch (Exception ex) { feedback.Text = ex.Message; }
            finally { upload.IsEnabled = import.IsEnabled = true; }
        };
        dialog.ShowDialog();
    }
    private async void FeishuStatusClick(object sender,RoutedEventArgs e) => await RefreshFeishuStatus();
    private async void FeishuPushClick(object sender,RoutedEventArgs e)
    {
        var current=CurrentV2;var refId=S(Ref,"id");
        if (current is null || refId.Length==0 || S(Ref?["v2"],"kind")!="spoken" || !FeishuReviewState.IsPending(current)) { FeishuStatusText.Text="请先选中一篇待审批的万物荟口播。"; return; }
        if (V2HasChanges()) { FeishuStatusText.Text="请先保存当前修改再送审。";return; }
        try
        {
            var action = AppSettings.IsColleague ? "v2-feishu-submit" : "v2-feishu-push";
            var result=await FeishuNativeBridge.RunAsync(_feishuSettings,new JsonObject { ["action"]=action,["ref_id"]=refId,["variant_id"]=_v2Variant },CancellationToken.None);
            var message=S(result,"message");await RefreshFeishuStatus();if (message.Length>0) FeishuStatusText.Text=message;
        }
        catch(Exception ex) { FeishuStatusText.Text=ex.Message; }
    }
    private async void FeishuChoosePendingClick(object sender,RoutedEventArgs e)
    {
        try
        {
            FeishuStatusText.Text="正在读取待审批稿…";
            var library=await _bridge.RunAsync(new JsonObject { ["action"]="creative-library" },_=>{},CancellationToken.None);
            var drafts=FeishuReviewState.Pending(library["v2_library"] as JsonArray ?? new());
            if(drafts.Count==0) { FeishuStatusText.Text="没有待审批稿。";return; }
            var dialog=new Window { Title="勾选要送飞书的待审批稿",Width=620,Height=500,Owner=Window.GetWindow(this),WindowStartupLocation=WindowStartupLocation.CenterOwner };
            var shell=new DockPanel { Margin=new Thickness(16) };
            var footer=new StackPanel { Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=new Thickness(0,10,0,0) };
            var cancel=new Button { Content="取消",IsCancel=true,Padding=new Thickness(16,6,16,6),Margin=new Thickness(0,0,8,0) };
            var send=new Button { Content="送选中稿件",IsDefault=true,Padding=new Thickness(16,6,16,6) };
            send.Click+=(_,_)=>dialog.DialogResult=true;footer.Children.Add(cancel);footer.Children.Add(send);DockPanel.SetDock(footer,Dock.Bottom);shell.Children.Add(footer);
            var entries=new StackPanel();var boxes=new List<(CheckBox Box,FeishuPendingDraft Draft)>();
            foreach(var draft in drafts) { var box=new CheckBox { Content=draft.Label,Margin=new Thickness(0,6,0,6),IsChecked=false };boxes.Add((box,draft));entries.Children.Add(box); }
            shell.Children.Add(new ScrollViewer { Content=entries,VerticalScrollBarVisibility=ScrollBarVisibility.Auto });dialog.Content=shell;
            if(dialog.ShowDialog()!=true) { FeishuStatusText.Text="已取消选择。";return; }
            var selected=boxes.Where(x=>x.Box.IsChecked==true).ToList();
            if(selected.Count==0) { FeishuStatusText.Text="请先勾选要送审的稿件。";return; }
            var items=new JsonArray();foreach(var entry in selected)items.Add(new JsonObject { ["ref_id"]=entry.Draft.RefId,["variant_id"]=entry.Draft.VariantId });
            var result=await FeishuNativeBridge.RunAsync(_feishuSettings,new JsonObject { ["action"]="v2-feishu-push",["items"]=items },CancellationToken.None);
            var message=S(result,"message");await RefreshFeishuStatus();if(message.Length>0)FeishuStatusText.Text=message;
        }
        catch(Exception ex) { FeishuStatusText.Text=ex.Message; }
    }

    private async Task ResolveFeishu(string choice)
    {
        if (FeishuConflicts.SelectedItem is not FeishuConflict conflict) { FeishuStatusText.Text="请先选择一条冲突。";return; }
        try
        {
            var result=await FeishuNativeBridge.RunAsync(_feishuSettings,new JsonObject { ["action"]="v2-feishu-resolve",["ref_id"]=conflict.RefId,["variant_id"]=conflict.VariantId,["choice"]=choice },CancellationToken.None);
            var message=S(result,"message");await RefreshFeishuStatus();if (message.Length>0) FeishuStatusText.Text=message;
        }
        catch(Exception ex) { FeishuStatusText.Text=ex.Message; }
    }
    private async void FeishuKeepLocalClick(object sender,RoutedEventArgs e) => await ResolveFeishu("local");
    private async void FeishuKeepRemoteClick(object sender,RoutedEventArgs e) => await ResolveFeishu("remote");

    private void V2Changed(object s, SelectionChangedEventArgs e)
    { if (!_painting && V2Variants.SelectedItem is Item item) { _v2Variant = item.Id; ShowV2(); } }
    private void V2StageClick(object s, RoutedEventArgs e)
    {
        if (V2Stage.SelectedValue is not string stage) { Status.Text = "请选择环节"; return; }
        if (Objects(Ref?["v2"]?["variants"]).Any() && !Confirm("更改环节会清除当前稿件，继续吗？")) return;
        Run(() => { var p = Request("v2-stage"); p["stage"] = stage; return p; });
    }
    private void V2VariantAction(string action) => Run(() =>
    {
        var p = Request(action); p["variant_id"] = _v2Variant ?? throw new InvalidDataException("请先选择稿件"); return p;
    });
    private JsonObject PublishFields() => new() { ["title"] = V2PublishTitle.Text, ["description"] = V2PublishDescription.Text,
        ["hashtags"] = ArrayOf(Lines(V2PublishTags.Text)) };
    private void V2PublishSaveClick(object s, RoutedEventArgs e) => Run(() =>
    {
        var p = Request("v2-publish-edit"); p["variant_id"] = _v2Variant ?? throw new InvalidDataException("请先选择稿件");
        p["publish_text"] = PublishFields(); return p;
    });
    private void V2ApproveClick(object s, RoutedEventArgs e)
    {
        if (V2HasChanges()) { Status.Text = "请先保存并复审正文或画面修改"; return; }
        Run(() =>
        {
            var p = Request("v2-approve"); p["variant_id"] = _v2Variant ?? throw new InvalidDataException("请先选择稿件");
            var existing = Objects(Ref?["v2"]?["variants"])
                .FirstOrDefault(variant => S(variant, "id") == _v2Variant)?["publish_text"];
            var fields = PublishFields();
            if (!string.IsNullOrWhiteSpace(V2PublishTitle.Text + V2PublishDescription.Text + V2PublishTags.Text)
                && (V2PublishTitle.Text != S(existing, "title") || V2PublishDescription.Text != S(existing, "description")
                    || !Lines(V2PublishTags.Text).SequenceEqual(Lines(Joined(existing?["hashtags"])))))
                p["publish_text"] = fields;
            return p;
        });
    }
    private void V2RejectClick(object s, RoutedEventArgs e) => V2VariantAction("v2-reject");
    private void V2RewriteClick(object s, RoutedEventArgs e) => V2VariantAction("v2-rewrite");
    private void V2AddRefClick(object s, RoutedEventArgs e)
    {
        var id = S(Ref, "id"); if (id.Length == 0) { Status.Text = "请先选择素材"; return; }
        _exportRefs.Add(id); V2SelectionSummary.Text = $"已选择 {_exportRefs.Count} 条素材送阅";
    }
    private void V2AddBatchItemClick(object s, RoutedEventArgs e)
    {
        var id = S(Ref, "id"); var variant = CurrentV2;
        if (id.Length == 0 || variant == null) { Status.Text = "请先选择稿件"; return; }
        if (S(variant, "status") != "已通过") { Status.Text = "只有人工通过的稿件可以组批"; return; }
        var vid = S(variant, "id");
        if (!_batchItems.Any(x => x.Ref == id && x.Variant == vid))
            _batchItems.Add((id, vid, S(Ref, "title") + "　" + vid + "　" + S(variant, "stage")));
        PaintBatchItems();
    }
    private void PaintBatchItems() => BatchItems.ItemsSource = _batchItems.Select(x => new Item(x.Ref + "\n" + x.Variant, x.Label)).ToList();
    private void V2RemoveBatchItemClick(object s, RoutedEventArgs e)
    {
        if (BatchItems.SelectedItem is not Item item) return;
        _batchItems.RemoveAll(x => x.Ref + "\n" + x.Variant == item.Id); PaintBatchItems();
    }
    private async Task<JsonObject?> BatchRequest(JsonObject request)
    {
        if (_operation != null) return null;
        using var token = new CancellationTokenSource(); _operation = token;
        try
        {
            _editor.IsEnabled = false; Stop.IsEnabled = true;
            var result = await _bridge.RunAsync(request, m => Status.Text = m, token.Token);
            if (result["voice_rotation"] is JsonObject rotation)
            {
                _state["voice_rotation"] = rotation.DeepClone();
                ShowVoiceRotation();
            }
            return result;
        }
        catch (Exception ex) { Status.Text = ex.Message; return null; }
        finally { _operation = null; _editor.IsEnabled = true; Stop.IsEnabled = false; }
    }
    private async void V2BatchListClick(object s, RoutedEventArgs e)
    {
        var result = await BatchRequest(new JsonObject { ["action"] = "v2-batch-list" });
        if (result == null) return;
        V2Batches.ItemsSource = Objects(result["batches"]).Select(b => new Item(S(b, "id"), S(b, "name") + "　" + S(b, "status"), StageCoverage(b["coverage"]))).ToList();
        Status.Text = "批次列表已刷新";
    }
    private static string StageCoverage(JsonNode? coverage)
    {
        var labels = new[] { ("label", "跨境标签违规"), ("ingredient", "跨境成分违规"), ("content", "成分含量不虚标"), ("certificate", "证书办理"), ("bonded", "入保税仓"), ("ecommerce", "跨境电商选品与平台规则") };
        return "环节覆盖：" + string.Join("，", labels.Select(x => x.Item2 + " " + (coverage?[x.Item1]?.ToString() ?? "0") + " 篇"));
    }
    private void V2BatchChanged(object s, SelectionChangedEventArgs e) => V2BatchDetails.Text = (V2Batches.SelectedItem as Item)?.Detail ?? "";
    private async void V2BatchCreateClick(object s, RoutedEventArgs e)
    {
        if (_batchItems.Count == 0) { Status.Text = "请先加入已通过的稿件"; return; }
        var items = new JsonArray(_batchItems.Select(x => (JsonNode)new JsonObject { ["ref_id"] = x.Ref, ["variant_id"] = x.Variant }).ToArray());
        var result = await BatchRequest(new JsonObject { ["action"] = "v2-batch-create", ["name"] = V2BatchName.Text, ["items"] = items });
        if (result == null) return; V2BatchDetails.Text = StageCoverage(result["batch"]?["coverage"]); Status.Text = S(result, "message");
        _batchItems.Clear(); PaintBatchItems(); V2BatchListClick(s, e);
    }
    private async void V2BatchAction(string action)
    {
        if (V2Batches.SelectedItem is not Item batch) { Status.Text = "请先选择批次"; return; }
        var result = await BatchRequest(new JsonObject { ["action"] = action, ["batch_id"] = batch.Id });
        if (result != null) { V2BatchDetails.Text = StageCoverage(result["batch"]?["coverage"]); Status.Text = S(result, "message"); }
    }
    private void V2BatchRenderClick(object s, RoutedEventArgs e) => V2BatchAction("v2-batch-render");
    private void V2BatchHandoffClick(object s, RoutedEventArgs e)
    {
        if (!AppSettings.IsColleague) V2BatchAction("v2-batch-handoff");
    }
    private async void V2ExportClick(object s, RoutedEventArgs e)
    {
        if (_exportRefs.Count == 0) { Status.Text = "请先将素材加入送阅"; return; }
        var dialog = new SaveFileDialog { Filter = "Markdown|*.md", FileName = "文案送阅.md" };
        if (dialog.ShowDialog() != true) return;
        try
        {
            var p = new JsonObject { ["action"] = "v2-export-scripts", ["ref_ids"] = ArrayOf(_exportRefs), ["output_path"] = dialog.FileName };
            var result = await _bridge.RunAsync(p, m => Status.Text = m, CancellationToken.None);
            Status.Text = "文案已导出：" + S(result, "path");
        }
        catch (Exception ex) { Status.Text = ex.Message; }
    }
    private void V2TranscribeClick(object s, RoutedEventArgs e) => Run(() => Request("v2-transcribe"));
    private void V2GenerateClick(object s, RoutedEventArgs e)
    {
        if (Ref?["v2"] != null && !Confirm("重新生成会替换已保存的全部 v2 变体，继续吗？")) return;
        var selectedKind = ((ComboBoxItem)V2Kind.SelectedItem).Tag.ToString();
        Run(() =>
        {
            var p = Request("v2-generate");
            p["kind"] = selectedKind;
            p["style"] = "creative";
            p["count"] = int.Parse(((ComboBoxItem)V2Count.SelectedItem).Content.ToString()!);
            p["source_text"] = V2Source.Text;
            p["replace"] = true;
            return p;
        });
    }
    private void SaveScreenTextClick(object s, RoutedEventArgs e)
    {
        if (V2SourceConfirmed.IsChecked != true) { Status.Text = "请先逐字对照原片并勾选核对"; return; }
        var kind = ((ComboBoxItem)V2Kind.SelectedItem).Tag.ToString();
        if (kind is not ("subtitles" or "fixed")) { Status.Text = "请先选择字幕叙述或纯空镜 / 固定标题片型"; return; }
        Run(() => { var p = Request("creative-save-screen-text"); p["kind"] = kind; p["text"] = V2Source.Text; return p; });
    }
    private void MarkSilentClick(object s, RoutedEventArgs e)
    {
        if (!Confirm("确认已查看原片，既无口播也无可用画面文字？")) return;
        Run(() => Request("creative-mark-silent"));
    }
    private void V2AppendClick(object s, RoutedEventArgs e)
    {
        var selectedKind = ((ComboBoxItem)V2Kind.SelectedItem).Tag.ToString();
        if (selectedKind == "auto") selectedKind = S(Ref?["v2_detection"], "kind");
        if (selectedKind is not ("spoken" or "subtitles")) { Status.Text = "请先核对原片并选择真人口播或字幕叙述片型"; return; }
        Run(() =>
        {
            var p = Request("creative-append"); p["kind"] = selectedKind;
            p["source_text"] = V2Source.Text; p["count"] = int.Parse(((ComboBoxItem)V2Count.SelectedItem).Content.ToString()!);
            p["source_confirmed"] = V2SourceConfirmed.IsChecked == true;
            p["append_existing"] = true; return p;
        }, result =>
        {
            var added = result["added_variant_ids"] as JsonArray;
            if (added?.FirstOrDefault() is { } first) { _v2Variant = first.ToString(); Paint(); }
        });
    }
    private bool V2HasChanges() => CurrentV2 != null && (V2Titles.Text != Joined(CurrentV2["title_lines"]) || V2Lines.Text != Joined(CurrentV2["lines"]) || V2Shots.Text != Joined(CurrentV2["shots"]) || V2Voice.Text != VoiceChoice(CurrentV2) || V2Focus.Text != S(CurrentV2, "focus") || V2Files.Text != string.Join("\n", Objects(CurrentV2["shot_files"]).Select(f => V2FileLine(f))));
    private void V2EditClick(object s, RoutedEventArgs e) => Run(() =>
    {
        var p = Request("v2-edit"); p["variant"] = _v2Variant ?? throw new InvalidDataException("请先选择变体");
        p["title_lines"] = ArrayOf(Lines(V2Titles.Text)); p["lines"] = ArrayOf(Lines(V2Lines.Text)); p["shots"] = ArrayOf(Lines(V2Shots.Text)); p["voice"] = V2Voice.Text; p["focus"] = V2Focus.Text;
        p["shot_files"] = new JsonArray(Lines(V2Files.Text).Select(ParseV2FileLine).ToArray());
        return p;
    });
    internal static JsonObject ParseV2FileLine(string line)
    {
        if (line == "-") return new JsonObject();
        var segments = line.Split(" || ", StringSplitOptions.None);
        var parsed = new JsonArray();
        foreach (var segment in segments)
        {
            var f = segment.Split('|').Select(x => x.Trim()).ToArray();
            if (f.Length < 2 || f.Length > 6 || string.IsNullOrWhiteSpace(f[0]) || !double.TryParse(f[1], NumberStyles.Float, CultureInfo.InvariantCulture, out var start) || !double.IsFinite(start) || start < 0)
                throw new InvalidDataException("素材格式：路径 | 非负起点秒 | 可选 x,y,w,h | 可选 contain");
            var entry = new JsonObject { ["file"] = f[0], ["source_start"] = start };
            if (f.Length >= 3 && f[2].Length > 0)
            {
                var crop = f[2].Split(',');
                if (crop.Length != 4 || !crop.All(x => int.TryParse(x.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out _)))
                    throw new InvalidDataException("取景须为四个整数 x,y,w,h");
                entry["crop"] = new JsonArray(crop.Select(x => (JsonNode?)JsonValue.Create(int.Parse(x.Trim(), CultureInfo.InvariantCulture))).ToArray());
            }
            if (f.Length >= 4 && f[3].Length > 0)
            {
                if (f[3] != "contain") throw new InvalidDataException("适配方式只支持 contain");
                entry["fit"] = f[3];
            }
            if (f.Length >= 5 && f[4].Length > 0)
            {
                if (!double.TryParse(f[4], NumberStyles.Float, CultureInfo.InvariantCulture, out var weight) || !double.IsFinite(weight) || weight <= 0)
                    throw new InvalidDataException("连续镜头的相对时长须为正数");
                entry["weight"] = weight;
            }
            if (f.Length == 6 && f[5].Length > 0) entry["label"] = f[5];
            if (segments.Length == 1 && entry["weight"] == null) return entry;
            parsed.Add(entry);
        }
        return new JsonObject { ["segments"] = parsed };
    }
    private void V2PickFileClick(object s, RoutedEventArgs e)
    {
        if (!int.TryParse(V2ShotNumber.Text, out var number) || number < 1 || number > Lines(V2Shots.Text).Length) { Status.Text = "请输入有效镜头序号"; return; }
        var d = new OpenFileDialog { Filter = "视频文件|*.mp4;*.mov;*.m4v;*.mkv;*.webm" }; if (d.ShowDialog() != true) return;
        var files = Lines(V2Files.Text).ToList(); while (files.Count < number) files.Add("-"); files[number - 1] = d.FileName + " | 0"; V2Files.Text = string.Join("\n", files);
    }
    private void V2RenderClick(object s, RoutedEventArgs e) => Run(() =>
    {
        if (V2HasChanges()) throw new InvalidDataException("请先保存修改并复审");
        if (S(CurrentV2, "ending_issue") is { Length: > 0 } issue) throw new InvalidDataException(issue);
        var p = Request("v2-render");
        p["variant"] = _v2Variant ?? throw new InvalidDataException("请先选择变体");
        return p;
    });
    private void V2SaveClick(object s, RoutedEventArgs e)
    {
        if (CurrentV2 == null) { Status.Text = "请先选择变体"; return; }
        if (V2HasChanges()) { Status.Text = "请先保存修改并复审"; return; }
        if (S(CurrentV2, "ending_issue") is { Length: > 0 } issue) { Status.Text = issue; return; }
        if (S(CurrentV2?["review"], "policy") != S(_state, "policy_key")) { Status.Text = "品牌资料或词库已更新，请重新生成或复审"; return; }
        if (S(CurrentV2?["review"], "level") == "block") { Status.Text = "文案命中禁止项，请重新生成"; return; }
        var d = new SaveFileDialog { FileName = "原文轻改变体.txt", Filter = "文本文档|*.txt" };
        if (d.ShowDialog() == true) try { File.WriteAllText(d.FileName, Joined(CurrentV2?["title_lines"]) + "\n\n" + Joined(CurrentV2?["lines"]), new UTF8Encoding(false)); Status.Text = "已保存到 " + d.FileName; } catch (Exception ex) { Status.Text = ex.Message; }
    }
    private void StopClick(object s, RoutedEventArgs e) => _operation?.Cancel();
    private void RefreshClick(object s, RoutedEventArgs e) => Run(() => Request("list"));

    // Reference-script library (reference_library.py). These ops return their own shapes,
    // so they bypass Run(), which would replace _state with the result.
    private bool _reflibLoaded;
    private void ReflibStatusClick(object s, RoutedEventArgs e) => ReflibAction("v2-reflib-status");
    private void ReflibStartClick(object s, RoutedEventArgs e) => ReflibAction("v2-reflib-start");
    private void ReflibWriteClick(object s, RoutedEventArgs e)
    {
        if (ReflibStage.SelectedItem is not ComboBoxItem stage) { Status.Text = "请先选择环节"; return; }
        var send = ReflibSendFeishu.IsChecked == true;
        if (send && !Confirm("写好的稿会直接送飞书审核，继续吗？")) return;
        ReflibAction("v2-reflib-write", new JsonObject
        {
            ["stage"] = stage.Tag?.ToString(), ["question"] = ReflibQuestion.Text.Trim(),
            ["count"] = int.Parse(((ComboBoxItem)ReflibCount.SelectedItem).Content.ToString()!), ["send_feishu"] = send
        });
    }
    private async void ReflibAction(string action, JsonObject? fields = null, Action? then = null)
    {
        Action? next = null;
        if (_operation != null) { Status.Text = "请等当前操作完成"; return; }
        using var token = new CancellationTokenSource(); _operation = token;
        var request = new JsonObject { ["action"] = action };
        if (fields != null) foreach (var pair in fields) request[pair.Key] = pair.Value?.DeepClone();
        var log = new List<string>();
        try
        {
            _editor.IsEnabled = false; Library.IsEnabled = false; Stop.IsEnabled = true;
            Status.Text = action == "v2-reflib-write" ? "正在按参考写稿…" : "正在读取参考文案库…";
            if (action == "v2-reflib-write") { ReflibReport.Text = ""; ReflibReport.Visibility = Visibility.Visible; }
            void Progress(string message)
            {
                Status.Text = message;
                if (action != "v2-reflib-write") return;
                log.Add(message); ReflibReport.Text = string.Join("\n", log); ReflibReport.ScrollToEnd();
            }
            var result = await _bridge.RunAsync(request, Progress, token.Token);
            _reflibLoaded = true;
            if (action == "v2-reflib-write")
            {
                var written = result["written"]?.GetValue<int>() ?? 0;
                var lines = new List<string> { $"写成 {written} 篇，试了 {result["references_tried"]} 条参考，" + (result["sent_to_feishu"]?.GetValue<bool>() == true ? "已送飞书。" : "存为待审批，没送飞书。") };
                foreach (var d in Objects(result["drafts"]))
                {
                    var c = d["checks"];
                    lines.Add($"《{string.Join(" ", (d["title"] as JsonArray ?? []).Select(t => t?.ToString()))}》　{S(d, "angle_type")}／{S(d, "hook_type")}");
                    lines.Add($"　参考：{S(d["reference"], "title")}");
                    lines.Add($"　最像旧稿：《{S(c?["nearest_old"], "title")}》{S(c?["nearest_old"], "ratio")}　开头最像 {S(c?["opening_max"], "ratio")}　重写 {S(c, "rewrites")} 次");
                }
                ReflibReport.Text = string.Join("\n", lines) + "\n\n过程：\n" + string.Join("\n", log);
                Status.Text = written > 0 ? $"已写成 {written} 篇，在对标列表里找「reflib-」开头的稿组审稿" : "这次没写成，过程见下方说明";
                next = () => ReflibAction("v2-reflib-status", then: written > 0 ? () => Run(() => Request("list")) : null);
                return;
            }
            ReflibStatus.Text = DescribeReflib(result);
            Status.Text = action == "v2-reflib-start" ? (result["worker_started"]?.GetValue<bool>() == true ? "后台转写已启动" : "后台转写本来就在运行") : "已完成";
            next = then;
        }
        catch (OperationCanceledException) { Status.Text = "已取消"; }
        catch (Exception ex) { Status.Text = ex.Message; if (action == "v2-reflib-write") ReflibReport.Text = string.Join("\n", log.Append("失败：" + ex.Message)); }
        finally
        {
            _operation = null; Stop.IsEnabled = false; _editor.IsEnabled = true; Library.IsEnabled = true;
            if (next != null) _ = Dispatcher.BeginInvoke(next, System.Windows.Threading.DispatcherPriority.Background);
        }
    }
    private static string DescribeReflib(JsonObject r)
    {
        var parts = new List<string>();
        foreach (var root in r["by_root"]?.AsObject() ?? [])
        {
            var skipped = root.Value?["skipped"]?.AsObject().Sum(p => p.Value?.GetValue<int>() ?? 0) ?? 0;
            parts.Add($"{root.Key}：可用 {root.Value?["ok"]}，待转写 {root.Value?["pending"]}，跳过 {skipped}");
        }
        parts.Add($"已打标签 {r["tagged"]}（本厂范围 {r["tagged_in_scope"]}）");
        parts.Add(r["worker_running"]?.GetValue<bool>() == true ? "后台转写运行中" : "后台转写未运行");
        return string.Join("；", parts);
    }
    private void FilmMusicClick(object sender, RoutedEventArgs e)
    {
        if (_painting) return;
        var enabled = FilmMusic.IsChecked == true;
        FilmMusic.IsChecked = Config?["bgm_enabled"]?.GetValue<bool>() ?? true;
        Run(() => { var p = Request("v2-production-music"); p["enabled"] = enabled; return p; });
    }
    private void FilmEffectsClick(object sender, RoutedEventArgs e)
    {
        if (_painting) return;
        var enabled = FilmEffects.IsChecked == true;
        FilmEffects.IsChecked = Config?["sound_effects_enabled"]?.GetValue<bool>() ?? true;
        Run(() => { var p = Request("v2-production-effects"); p["enabled"] = enabled; p["include_state"] = true; return p; });
    }
    private async void CheckProductionSyncClick(object sender, RoutedEventArgs e)
    {
        var button = (Button)sender;
        button.IsEnabled = false;
        try
        {
            var issues = await ProductionSyncStatus.CheckAsync(_bridge, CancellationToken.None);
            if (issues.Length == 0) Status.Text = "生产设置同步检查通过";
            else MessageBox.Show(string.Join(Environment.NewLine, issues), "需要同步的生产入口",
                MessageBoxButton.OK, MessageBoxImage.Information);
        }
        catch (Exception ex) { Status.Text = "无法完成同步检查：" + ex.Message; }
        finally { button.IsEnabled = true; }
    }
    private void PreviewVoiceClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string voice }) return;
        Run(() => new JsonObject { ["action"] = "v2-voice-preview", ["voice"] = voice },
            result =>
            {
                _voicePreviewPlayer?.Stop();
                _voicePreviewPlayer?.Dispose();
                _voicePreviewPlayer = new System.Media.SoundPlayer(S(result, "audio_file"));
                _voicePreviewPlayer.Play();
            });
    }
    private void LibraryChanged(object s, SelectionChangedEventArgs e)
    {
        if (_painting || Library.SelectedItem is not Item item) return;
        _v2Variant = null; Run(() => new JsonObject { ["action"] = "list", ["id"] = item.Id });
    }
    private void FetchClick(object s, RoutedEventArgs e) => Run(() => { var p = Request("fetch"); p["text"] = Links.Text; return p; });
    private void LoginClick(object s, RoutedEventArgs e) => Run(() => { var p = Request("login"); p["platform"] = ((Button)s).Tag.ToString(); return p; });
    private void Import(string[] paths) => Run(() =>
    {
        var p = Request("import"); p["paths"] = ArrayOf(paths); p["meta"] = new JsonObject
        {
            ["platform"] = Platform.Text.Trim(),
            ["source_url"] = Source.Text.Trim(),
            ["likes"] = Likes.Text.Trim()
        }; return p;
    });
    private void FilesClick(object s, RoutedEventArgs e) { var d = new OpenFileDialog { Multiselect = true, Filter = "视频|*.mp4;*.mov;*.m4v;*.mkv;*.webm" }; if (d.ShowDialog() == true) Import(d.FileNames); }
    private void FolderClick(object s, RoutedEventArgs e) { var d = new OpenFolderDialog(); if (d.ShowDialog() == true) Import([d.FolderName]); }
    private void ImportInboxClick(object s, RoutedEventArgs e) => Import([]);
    private void DropFiles(object s, DragEventArgs e) { if (e.Data.GetData(DataFormats.FileDrop) is string[] files) Import(files); }
    private void InboxClick(object s, RoutedEventArgs e) { try { var p = S(_state, "inbox"); Directory.CreateDirectory(p); OpenPath(p); } catch (Exception ex) { Status.Text = ex.Message; } }
    private void PreviewClick(object s, RoutedEventArgs e) { try { OpenPath(S(Ref, "path")); } catch (Exception ex) { Status.Text = ex.Message; } }
    private void Extract(string? srt) { if (!CanReplaceStructure()) return; Run(() => { var p = Request("extract"); p["subtitle"] = srt; return p; }, _ => Tabs.SelectedIndex = 1); }
    private void ExtractClick(object s, RoutedEventArgs e) => Extract(null);
    private void ExtractSrtClick(object s, RoutedEventArgs e) { var d = new OpenFileDialog { Filter = "带时间戳的字幕|*.srt" }; if (d.ShowDialog() == true) Extract(d.FileName); }
    private void SaveTemplateClick(object s, RoutedEventArgs e)
    {
        if (!CanReplaceStructure()) return;
        Run(() =>
        {
            var p = Request("template"); var t = Ref?["template"]?.DeepClone() as JsonObject ?? throw new InvalidDataException("请先提取模板");
            t["name"] = TemplateName.Text; t["hook_end"] = HookEnd.Value; t["ending_start"] = EndingStart.Value; t["hook"] = HookPattern.Text;
            t["ending"] = EndingPattern.Text; t["summary"] = Summary.Text; t["rhythm"] = Rhythm.Text;
            t["has_presenter"] = Presenter.IsChecked;
            t["units"] = ArrayOf(Lines(Units.Text).Select(line => { var f = Parts(line, 4); return new { purpose = f[0], visual = f[1], pattern = f[2], weight = double.Parse(f[3], CultureInfo.InvariantCulture) }; })); p["template"] = t; return p;
        });
    }
    private JsonObject ReadBrand() => new()
    {
        ["name"] = BrandName.Text.Trim(),
        ["selling_points"] = ArrayOf(Lines(Selling.Text)),
        ["proof_points"] = ArrayOf(Lines(Proof.Text)),
        ["audience"] = ArrayOf(Lines(Audience.Text)),
        ["call_to_action"] = ArrayOf(Lines(Ctas.Text)),
        ["forbidden_notes"] = Notes.Text.Trim()
    };
    private JsonObject ReadRules()
    {
        var rules = Config!["rules"]!.DeepClone().AsObject();
        rules["categories"] = ArrayOf(Lines(Dictionary.Text).Select(line =>
        {
            var f = Parts(line, 3);
            return new { level = f[0], name = f[1], words = Words(f[2]) };
        }));
        return rules;
    }
    private void SettingsClick(object s, RoutedEventArgs e) => Run(() =>
    {
        var p = Request("settings"); var cfg = Config!.DeepClone().AsObject();
        cfg["brand"] = ReadBrand(); cfg["rules"] = ReadRules();
        cfg["enabled"] = EnabledBrand.IsChecked == true; cfg["voices"] = ArrayOf(Words(Voices.Text)); cfg["threshold"] = int.Parse(Threshold.Text);
        cfg["writing_provider"] = WritingProvider.SelectedIndex == 1 ? "configured" : "codex";
        var mapping = new JsonObject(); foreach (var line in Lines(Mapping.Text)) { var f = Parts(line, 3); mapping.Add(f[0], new JsonObject { ["folders"] = ArrayOf(Words(f[1])), ["types"] = ArrayOf(Words(f[2])) }); }
        cfg["mapping"] = mapping; p["settings"] = cfg; return p;
    });
    private void TestClick(object s, RoutedEventArgs e) => Run(() =>
    {
        var p = Request((s as Button)?.Tag as string ?? "test");
        p["text"] = TestCopy.Text;
        p["preview"] = new JsonObject { ["brand"] = ReadBrand(), ["rules"] = ReadRules() };
        return p;
    }, r => TestOutput.Text = ReviewText(r["review"]));

}
