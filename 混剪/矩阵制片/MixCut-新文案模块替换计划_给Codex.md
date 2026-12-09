# MixCut 新文案模块替换计划（给 Codex）

用户 2026-12-01 决定：

1. 删除旧的「5＋5＋5」文案拼接和「从 125 种中选 15 条」，连同旧的文案数据一起删，避免新旧混在一起。
2. 换成新的文案模块：素材 → 对应环节 → 每条素材写 3 个角度的完整口播 → 逐篇审批 → 组批次 → 出片 → 送发布中心收件。
3. 先测文案，用户看过文案再测视频。

本计划和《MixCut-文案按环节生成_给Codex.md》配套。那份讲文案要求，本计划讲代码怎么替换、按什么顺序做、怎么验收。两份冲突时以本计划为准。文案标准见 `F:/codex/.agents/skills/rewrite-wanwuhui-videos/SKILL.md`。

MixCut 源码根目录：`F:/codex/WHFactory/project/work/mixcut-windows-main`。下文代码路径都相对于 `src/MixCut/Resources/Brand/`，另有说明的除外。

---

## 一、现状地图

| 部分 | 旧路线（5＋5＋5，要删） | v2 路线（保留并扩展） |
| --- | --- | --- |
| 生成 | `studio.py` 的 `generate`、`regenerate` → `scripts.generate_group` 分别写钩子、中段、结尾 | `v2-generate` → `v2_generation.generate`，按一条素材写整篇，`count` 默认 3 |
| 审批 | `approve`、`reject`、`edit` 按段审批；`factory-ending` 选代工版或卫生版结尾 | 只有自动复审（`review_v2`、`audit_attribution`、`quality_review`），**没有人工通过/驳回** |
| 收尾 | `factory_endings.py` 三条路线 `risk`、`hygiene`、`oem` | 同样用这三条路线（`company_route`、`check_company_ending`） |
| 组合与批次 | `original-pairs`、`batch`（`batches.plan` → `scripts.select_combos`，125 选 15）、`replace`、`title`、`candidates`、`match`、`batch-cue-*`、`batch-factory-*` | **没有批次** |
| 出片 | `render`、`preview` → `render.render_batch`，固定 15 条 | `v2-render` → `v2_video.render_variant`，一次出一篇 |
| 送发布中心 | `batch-handoff` → `render.handoff_batch`（调用 `Resources/delivery.py`） | **没有** |
| 界面 | `Views/ContentProductionView.xaml` 的「脚本审批」页（生成 / 续写 5＋5＋5）和「选片与素材」页（从 125 种中选 15 条） | v2 页面 |

**v2 借用旧文件的地方（删除前必须先迁出）：**

- `v2_generation.py` 从 `scripts.py` 引用 `local_check`、`require_brand`、`review_many`、`seconds`、`normalized`；从 `factory_endings.py` 引用收尾函数。
- `v2_video.py` 从 `matching.py` 引用 `catalog`、`keywords`、`excluded_factory_media`、`reviewed_factory_sha`；从 `render.py` 引用 `Speech`、`run`、`timestamp`、`styled_text`。
- `studio.py` 的 `v2-render` 引用 `scripts.local_check`、`scripts.normalized`。

---

## 二、阶段 0｜清点和备份旧数据

先列清单，给出备份，再删除。

1. **生成清单**：输出 `旧文案清单.json`，列出以下各项的路径、大小和 SHA-256，数据库字段列出 ref id 和字段名。
   - 数据库里每个 ref 的 `drafts`、`pending_drafts`、`pending_policy`、`batch`、`original_pairs` 等 5＋5＋5 字段。
   - 用旧三条收尾路线生成的 v2 `variants`。
   - 旧批次导出的成片和 `成片验收.json`。
   - `F:/codex/矩阵制片/内容生产数据/` 下 5＋5＋5 和 15 条批次相关的文件，例如 `万物荟跨境保健食品-15条口播文案-送阅.md`、`验收样例/06-…`、`样片/五篇原稿-…`。
   - 只讲旧流程的文档，例如 `docs/新窗口接手_05文案裂变与按稿选镜_2026-11-30.md`、`docs/验收/05-*`、`docs/验收/06-*`、`docs/验收/05-06-*`。
2. **整体备份**：把清单里的文件，加上一份数据库副本，打包到工作区以外的 `E:/MixCut-旧文案备份-20261201/`。Codex 平时不会去读这个目录。
3. **删除**：备份校验通过后，从数据库删掉上述字段，从工作区删掉上述文件和文档。`docs/进度.md` 里 05、06 的长段落换成一段话：「5＋5＋5 文案拼接已于 2026-12-01 停用并删除，旧数据备份在 E:/MixCut-旧文案备份-20261201/。」
4. **不要动**：
   - 对标来源本身（ref 的原片、转写、cues、模板、范围标记）。它们是新模块的素材。
   - 发布中心的账号、任务和发布记录。
   - `F:/codex/矩阵成片/` 下的成片。
   - WWHP 工厂混剪项目。
   - 03 发布、07 对标下载等与文案无关的验收记录。

---

## 三、阶段 1｜删除旧代码

1. **先迁出共用函数**：
   - 把 `local_check`、`review_many`、`require_brand`、`seconds`、`normalized`，以及 v2 还在用的校验函数，移到新文件 `compliance.py`。
   - `matching.py` 中 v2 用到的四个函数，和 `render.py` 中 v2 用到的 `Speech`、`run`、`timestamp`、`styled_text`，保留在原文件，或移到 `media_common.py`。
   - 改好所有 import，跑一遍 v2 现有测试，确认通过后再删。
2. **删除 `studio.py` 里的旧操作**：`generate`、`regenerate`、`approve`、`reject`、`edit`（旧段落版）、`factory-ending`、`original-pairs`、`batch`、`match`、`batch-cue-matching`、`batch-cue-bindings`、`replace`、`title`、`candidates`、`export`、`render`、`preview`、`batch-handoff`、`batch-factory-*`，以及 `state()` 里返回段落和批次的字段。
3. **删除旧模块和函数**：
   - 整个 `batches.py`。
   - `scripts.py` 中的段落生成、配对、组合和选择函数（`group_plan`、`generate_group`、`approval`、`ensure_factory_variants`、`combo_*`、`approved_pool`、`make_original_pairs`、`pair_map`、`select_*`、`validate_selection` 等）；迁出共用函数后，`scripts.py` 若已空就整个删掉。
   - `render.py` 中的 `render_batch`、`handoff_batch` 和 15 条批次专用代码。
   - `factory_batch.py`、`factory_planner.py`，以及只服务旧批次的 `factory_auto.py`。删除前用全文搜索确认 v2 和其他功能没有调用。
4. **收尾**：删除 `factory_endings.py`，由阶段 2 的 `stages.py` 代替。
5. **删除旧提示词**：`Prompts/brand_script_generation.md`、`recombination_principles.md`、`video_recombination_prompt.md` 等只服务旧路线的文件，同样先搜索确认无人使用。
6. **界面**：删除 `ContentProductionView.xaml` 的「脚本审批」页和「选片与素材」页，以及 `.xaml.cs` 里对应的事件处理。
7. **测试**：删除或改写只测旧路线的测试，例如 `src/MixCut.Tests/CreativeBatchPolicyTests.cs`、`NarrativeCandidatePoolTests.cs`、`NarrativeSlotTests.cs`、`FactoryEndingDubbingTests.cs` 中针对 5＋5＋5 的部分，以及 `scripts/smoke` 里点击「GenerateScripts」「从 125 种中选 15 条」的界面测试。

**阶段 1 验收**

- 全文搜索 `5＋5＋5`、`select_combos`、`generate_group`、`combo_drafts`、`render_batch`、`handoff_batch`、`ending_route`、`ScriptTab`、`GenerateScripts`，只允许出现在 `docs/进度.md` 的那段停用说明里。
- 构建通过，应用能启动并打开内容生产页。
- v2 生成和单篇出片仍可用（用旧收尾也行，阶段 2 再换）。

---

## 四、阶段 2｜新文案模块（在 v2 上扩展）

### 1. 环节和话术

- 新建 `stages.py`，内含五个环节、一个电商类型和“不适用”：`label`（跨境标签违规）、`ingredient`（跨境成分违规）、`content`（成分含量不虚标）、`certificate`（证书办理）、`bonded`（入保税仓）、`ecommerce`（电商选品与平台规则，面向电商卖家，讲为什么选择万物荟）、`none`（不适用）。
- 把 `F:/codex/万物荟/WWHP/.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md` 复制为 `Prompts/wanwuhui_stage_scripts.md`，文件头写明来源和日期。`stages.py` 按环节读取「会遇到什么 / 生产前要注意 / 公司话术」。
- 每个环节定义收尾的核心说法检查。例如 `bonded` 要同时包含“法务团队”“保税仓对于不同成分的政策”“先给你入仓建议，再往下做”。`ecommerce` 要包含“跨境电商行业”“深耕十多年”“熟悉各个平台规则”“留存跟踪不同平台的产品销售情况”“少走弯路”。全文另外检查不出现“贴牌”。

### 2. 环节判断

- `classify_stage(ref, source)`：先用文案标准「二、素材怎样对应到环节」里的关键词对应表判断；没命中或命中多个时，再请模型在八个选项里选一个，并写一句理由。讲保税仓、进仓的归 `bonded`；讲平台运营、选品、卖得好不好的归 `ecommerce`。
- 判断只看口播、字幕和已校正画面，不看文件名和路径。
- 结果存入 `ref["v2"]["stage"]`、`ref["v2"]["stage_reason"]`。新增 `v2-stage` 操作，让人工改环节；改完后需要重新生成。
- 判为 `none` 的素材不生成，界面显示原因。

### 3. 生成多角度整篇

- `v2_generation.generate` 的 `count` 默认 3，上限 5。
- 先生成计划。每篇计划包含：
  - `angle_type`：判断顺序、二选一、照搬别人、时间点、后果倒推、两件事清单、误区纠正，七选一。
  - `hook_type`：钩子类型。
  - `object`：具体对象。
  - `opening`：开头。
- 同一组的 `angle_type`、`hook_type`、`object` 都不能重复，开头相似度沿用现有 `SequenceMatcher` 检查。原素材钩子只给其中一篇沿用。
- 提示词带上：本环节那一节话术、文案标准「三、每篇的写法」和「同一环节写多个角度」、事实边界。用新的环节收尾检查替换 `company_route`、`check_company_ending`、`company_ending_issue` 里的三条旧路线。
- 每篇保存 `stage`、`angle_type`、`hook_type`、`object`、`source_hook`、`hook_reason`、`estimated_seconds`。

### 4. 逐篇人工审批

- 每篇增加 `status`：待审批、已通过、已驳回。新增 `v2-approve`、`v2-reject` 两个操作。
- 修改正文后回到待审批。只有已通过的稿才能进入批次。单篇预览出片可以不要求已通过。

### 5. 界面

新的「文案」页：

- 左侧：素材列表，显示环节标签（可改）。
- 右侧：这条素材的 3 篇稿件卡片。每张卡片显示切入角度、钩子类型、具体对象、预计时长、复审结果和审批状态，并提供编辑、通过、驳回、重写本篇四个操作。
- 新增一个按钮「导出本批文案给我看」，把选中素材的全部稿件按文案标准的交稿格式导出成 md。

---

## 五、阶段 3｜批次、出片和送发布中心

- 新增 `v2_batches.py`：批次由已通过的整篇组成，可以跨素材挑选，数量由用户定。组批时提示环节覆盖情况，例如本批有 3 篇入保税仓、0 篇跨境标签违规。
- 出片沿用 `v2_video.render_variant`，逐篇渲染。批次目录写 `成片验收.json`，记录每篇的 ref、稿件 id、审批时的文本哈希、配音、时长和文件 SHA。
- 送发布中心：参照被删的 `render.handoff_batch`，用 `Resources/delivery.py` 写入发布中心收件目录。交付记录要包含发布中心现有导入所需的标题、批次和指纹，现有的目录收取和排期逻辑不改。
- 只送入收件目录、生成草稿。**不确认排期，不发布。**

---

## 六、测试顺序（每一关过了才进下一关）

| 关 | 内容 | 通过标准 | 谁确认 |
| --- | --- | --- | --- |
| T1 单元测试 | 环节判断（关键词和人工改环节，含 `bonded` 与 `ecommerce` 的区分）、角度去重、七类收尾检查的正例和反例、“贴牌”拦截、旧路线搜索为零 | 全部通过 | Codex |
| T2 文案测试 | 用 `F:/codex/万物荟/WWHP/project/outputs/工厂混剪文案/4条原视频文案.txt` 的 4 条原片，在应用里走一遍：素材 → 环节 → 每条 3 篇，用「导出本批文案给我看」交给用户 | 环节判断合理；每组三篇角度、钩子、对象互不相同；收尾符合环节话术；时长合适；质量接近文案标准第二部分的示范稿 | **用户看文案后确认，未确认不进 T3** |
| T3 视频测试 | 用户通过的稿件里挑 2–3 篇，在应用里出片 | 配音和文字一致，画面与内容相符，整片能完整解码 | **用户看片确认** |
| T4 批次测试 | 用已通过的稿组一个小批次，出片后送发布中心收件 | 发布中心生成草稿，未确认、未发布 | Codex，结果报给用户 |
| T5 回归 | `dotnet test`、Python 测试、桌面界面测试、干净 Windows 沙盒 | 全部通过；原有素材导入、对标下载、发布中心功能不受影响 | Codex |

跑沙盒测试时，每次只开一个 Windows 沙盒。重开前先等上一个沙盒和 `WindowsSandboxClient` 退出。否则旧窗口会弹出「The connection to the sandbox was lost / 0x80072746」。

---

## 七、不要做

- 不发布、不确认排期。真实账号的发布另由用户决定。
- 不改 WWHP 工厂混剪项目和 `F:/codex/矩阵成片/` 的成片。
- 公司说法只用环节话术，不自己补能力、数据、时长或承诺。禁用词只有“贴牌”。
- 不在本次顺手重构与文案无关的代码。

## 交付时报告

1. 阶段 0 的清单和备份位置。
2. 删除了哪些文件和函数，迁出了哪些共用函数。
3. T1–T5 的结果；T2 的文案 md 和 T3 的视频路径。
4. 还没做完或需要用户决定的事。
