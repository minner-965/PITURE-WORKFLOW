# 内容生产原型脚本（2026-11-30，Claude Code 验证过的做法，供 Codex 产品化参考）

都在后台运行，复用 MixCut 阶段 07 的下载链路（`矩阵制片\content\downloads.py`、锁定版 TikTokDownloader、抖音下载专用账号）。

| 脚本 | 作用 | 运行 |
|---|---|---|
| `fetch_ref.py` | 不开界面调用 `downloads.fetch()` 下载分享链接（跳过 AI 模板提取） | `F:\codex\WechatVideo\_kit\runtime\python\python.exe -B -X utf8 fetch_ref.py "<分享文字>"`（工作目录 `F:\codex`） |
| `search_douyin.py` | 在 TikTokDownloader 的 env 里调 `APIServer.handle_search(VideoSearch)`，返回作品 id、描述、作者、时长、互动数 | 由 `keyword_fetch.py` 调用 |
| `keyword_fetch.py` | `search 关键词...` 列候选；`fetch 作品ID...` 用 `fetch()` 下载入库 | 同 `fetch_ref.py` 的解释器 |
| `search_batch.py` | 批量关键词慢速搜索（间隔 18–28 s，空结果 45 s 后重试一次），结果累积到 JSON，可断点续跑 | `search_batch.py OUT.json 关键词...` |
| `split_shots.py` | 把对标库里的视频拆成单镜头片段（场景检测 + 黑边裁切 + 叠化检测兜底），写 `来源.json` 和 `镜头表.jpg` | `D:\ComfyUI\python_embeded\python.exe -I split_shots.py <目标根目录> <分组> <对标库ID前缀...>` |
| `open_douyin_search.cjs` | 打开下载专用账号的浏览器窗口到抖音搜索页，供人手动通过验证（搜索返回 verify_check 时用） | `F:\codex\WechatVideo\_kit\runtime\node\bin\node.exe open_douyin_search.cjs 关键词` |
| `search_raw.py` | 诊断：打印抖音搜索原始响应和 search_nil_info（空结果时看原因） | 同 search_douyin.py |

实测要点：
- 抖音搜索返回空有两种原因：①出口 IP 在国外（Clash 全局模式），已改为抖音域名直连；②`search_nil_info.search_nil_type = verify_check`，账号要人工过一次验证。每次搜索返回 10 条。
- 设备商（包装机、胶囊机厂家）的视频在设备类关键词下占多数，画面是机器特写，适合参考构图。
- 加了黑边的竖屏（画面在中间一条带里）和用叠化转场的片子，ffmpeg 场景分数检测不到切点，所以有裁切和叠化两层兜底。
- 拆出的片段放在素材库 `E:\共享文件夹\素材库\网络素材（抖音）\`。工厂混剪脚本（`work\wanwuhui_1125`）虽然递归扫描整个 `E:\共享文件夹` 建索引，但每集只用配方里按内容哈希点名的镜头，新增文件夹不会被自动剪进去；MixCut 素材匹配按文件夹关键词映射，要用时把镜头挂到对应映射即可。

