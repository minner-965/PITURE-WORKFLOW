# MixCut 02 修复交接｜抖音上传失败已修复并正式发布

接续《MixCut-02-抖音上传失败排查交接.md》。第 032 条《节日礼盒赶档期，从哪天往回排》于本机时间 2026-11-28 00:36 由 MixCut 原任务正式发布，创作者中心「内容管理 → 作品」中同名作品只有 1 条，状态「已发布」。02 的抖音真实发布验收已通过。

项目源码根目录：`F:/codex/WHFactory/project/work/mixcut-windows-main`。下文路径都相对于该目录。

## 一句话结论

问题出在浏览器驱动侧（诊断分类 A），与网络线路和抖音平台无关。上游给上传页面注入的 stealth 脚本会使 Patchright 改写页面的 CSP，导致上传 SDK 用来处理视频的 Worker 被浏览器拦截，视频分片因此一直没有发出。去掉这一处注入即可。

## 根因

1. 抖音创作者中心实际执行的 CSP 只有 `report-to`、`report-uri` 和 `upgrade-insecure-requests`，没有 `script-src` 和 `worker-src`，正常浏览器允许 `blob:` Worker。
2. social-auto-upload 的 `DouYinVideo.upload` 调用 `set_init_script(context)`，用 `context.add_init_script` 注入 stealth.min.js。
3. 只要存在 init script，Patchright 1.58.2 就会拦截 HTML 响应并改写 CSP。代码位于发布组件的 `venv/Lib/site-packages/patchright/driver/package/lib/server/chromium/crNetworkManager.js`，`RouteImpl.fulfill` 调用 `_fixCSP`。页面没有 `script-src` 时，它会补上 `script-src 'self' 'unsafe-eval' 'unsafe-inline' *`。
4. `worker-src` 缺省时继承 `script-src`，而 `*` 不包含 `blob:`。上传 SDK `lib-byted-uploader.*.js` 在传输阶段创建 `blob:` Worker 时被强制拦截，SDK 上报 `errorCode 1003000`，页面显示「上传失败，重新上传」。
5. 自带 Chromium 和本机 Chrome 都通过 Patchright 驱动，所以两者都失败；本地测试页没有注入脚本，所以能完整读取文件。原交接里提到的「6 个 POST、44～53,928 字节」，是 Worker 被拦截后剩下的 init 和辅助请求，并不是视频分片。

## 修复内容

补丁文件：`F:/codex/矩阵制片/MixCut-02-抖音上传修复.patch`（统一 diff，共 152 行，基准为修复前的安装版文件）。两个文件均保持 CRLF 换行。

| 文件 | 改动 | SHA-256（修复后） |
| --- | --- | --- |
| `sidecar/apply_patches.py` | `patch_video` 只删除 `DouYinVideo.upload` 中的 `context = await set_init_script(context)` 这一行。定位从已插入的 `publish_events` 导入行之后开始，因此账号检查、扫码和图文上传中的另外 3 处调用保持不变。不放宽任何 CSP，Patchright 本身承担反自动化识别。 | `751f3a079f009d631b0b21aade0f67c8f8a9f531c851c1ae38e3f8583b36fe62` |
| `sidecar/publish_events.py` | 补全 `record_transfer_error` 的盲区，见下表。 | `9eee40eeeee360d8447b33c07186562cffc593eb10d54618e55ef3b30254da69` |

`publish_events.py` 的具体改动：

| 改动 | 说明 |
| --- | --- |
| 识别业务码 | HTTP 200 中的业务错误也会记录：上传网关 `code` 不是 2000，或 VOD 接口返回 `ResponseMetadata.Error`，记为「业务码 N」。 |
| 保留首个错误 | 只记第一条错误，后续由它引起的重试和取消不再覆盖。 |
| 报告挂起请求 | 页面报失败时，如有上传请求超过 10 秒仍未结束，在失败原因中注明。 |
| 报告最大请求 | 没有错误码时，给出上传节点收到的最大请求字节数，可区分「分片没发出」和「分片发出后失败」。 |
| 收紧上传请求判断 | 改由 `is_transfer` 判断，只看上传域名和非 GET 请求。创作者页面自身路径含 upload，不再被计入。 |
| 修复进度读取 | 进度百分比在读取瞬间消失时，不再卡住 30 秒。 |

新增的诊断与回归文件，不进入安装包：

| 文件 | 用途 | SHA-256 |
| --- | --- | --- |
| `sidecar/diag_douyin_upload.py` | 只上传、不发布的诊断入口。复用安装版组件和账号，通过 CDP 采集 Worker、上传请求、CSP 问题和 SDK 上报，并按 A/B/C 自动判定。签名和令牌只保留键名。 | `701d4e75ceba21018f26f888263556002ea97f93e97fa5eb4559f5ad279b0920` |
| `scripts/smoke/test-douyin-upload-diag.py` | 离线回归，用本地模拟服务替代抖音页面和上传节点，共 6 个场景，另含判定规则检查。 | — |

## 已验证

| 验证 | 结果 |
| --- | --- |
| 只上传诊断，修复前（2 次） | 判定 A。8 次强制执行的 `worker-src` 拦截，未创建 Worker，没有 `phase=transfer`、finish 或提交，发布点击 0 次。记录：`docs/验收/02-抖音上传诊断-代理.json` |
| 只上传诊断，修复后 | 判定 OK。两个分片 5,242,880 和 7,691,411 字节，合计 12,934,291 字节，与原片一致；finish 返回 2000，CommitUploadInner 成功；发布点击 0 次。记录：`docs/验收/02-抖音上传诊断-修复后.json` |
| 离线回归 | 6 个场景全部得到预期判定：正常、Worker 被拦截、分片断连、提交被拒、抖音同款 CSP 加注入、同款 CSP 不注入。原有的 `test-publishing-events.py` 也通过。 |
| 打补丁核对 | 用 `sidecar/dist/runtime.zip` 中锁定的上游原文执行 `patch_video`，结果与修复前的安装版只差删除的那一行。 |
| 正式发布 | 原任务于 00:33:12 领取，00:36:17 记为已发布。平台作品列表核对通过，见下一节。 |

## 当前部署状态

| 位置 | 状态 |
| --- | --- |
| 桌面程序 `F:/codex/矩阵制片/程序/MixCut` | 已更新 `sidecar/publish_events.py` 和 `sidecar/apply_patches.py`，旧文件备份在 `previous-files/sidecar-20261128`。 |
| 本机发布组件 `%LOCALAPPDATA%/MixCut/sidecar` | 已执行「安装 / 修复」（`setup.ps1`），版本从 df617df7b8234aea 更新为 6f36860fa5014f3f。自检通过，账号会话保留。 |
| Codex 启动入口（LocalAppData 被重定向到 `Packages/OpenAI.Codex_2p2nqsd0c76g0/LocalCache/Local/MixCut/sidecar`） | 未更新，仍为 811123962fd94990，且没有账号会话。 |
| 正式安装包、`mixcut-inbox-1795832191723` 等其他构建 | 未更新。 |

## 对接步骤

1. 把补丁合入你维护的源码，可以直接用补丁，也可以复制上表中的两个文件。合入后核对 SHA-256；如需与安装检查一致，保持 CRLF 换行。
2. 只需更新 sidecar 的 Python 文件，不涉及 C#。正常打包时，`MixCut.csproj` 会把它们复制到输出目录的 `sidecar/` 下。
3. 在每个启动入口打开「设置 → 发布组件 → 安装 / 修复」。只要安装的组件与程序自带的文件不一致，MixCut 就会拒绝发布并提示这一步，所以从 Codex 入口启动时必须先做。
4. 安装后检查当前组件目录中的 `vendor/social-auto-upload/uploader/douyin_uploader/main.py`。`DouYinVideo.upload` 内不应再出现 `set_init_script(context)`，全文件剩 3 处属于正常情况。
5. 回归：用发布组件自带的 Python 运行离线测试。

~~~powershell
$r = "$env:LOCALAPPDATA\MixCut\sidecar\releases\$(Get-Content $env:LOCALAPPDATA\MixCut\sidecar\current.txt)"
& "$r\venv\Scripts\python.exe" scripts\smoke\test-douyin-upload-diag.py
~~~

6. 遇到新的上传失败时，先跑只上传诊断，不会发布。如果组件版本早于本次修复，加 `--without-init-script` 即可验证修复效果。

~~~powershell
& "$r\venv\Scripts\python.exe" sidecar\diag_douyin_upload.py --account <账号键> --file <MP4> --title <标题> --sha256 <指纹>
~~~

## 注意

- 不要通过放宽浏览器 CSP 或改动 Patchright 来解决这个问题。本次修复只去掉了多余的注入，页面仍执行抖音原有的 CSP。
- Patchright 的无界面精简版浏览器会忽略 `--no-proxy-server`，仍走系统代理；有界面的 Chromium 正常直连。正式发布使用有界面浏览器，不受影响。离线回归因此使用完整版 Chromium。
- 为了让第 032 条排在当晚，排期时临时追加了 00:27–01:06 发布时段，确认后已恢复为 `09:00-11:30,12:00-13:30,17:30-21:30`。

## 待办

- 小红书和视频号的上传同样调用 `set_init_script`，尚未核查是否受到同类影响。可以用同样的方法检查：只上传诊断时，看 `Audits` 中有没有强制执行的 `worker-src` 拦截。
- 第 032 条平台未返回作品链接，任务记录中 `PostUrl` 为空，需要时可以到作品管理中查看。
