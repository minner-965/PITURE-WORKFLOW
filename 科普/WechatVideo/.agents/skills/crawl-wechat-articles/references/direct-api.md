# Direct WeRead contract and audit boundaries

Validated on 2026-10-18; these are undocumented platform endpoints, not a permanent service guarantee.

## Login and initialization

1. `GET https://i.weread.qq.com/wxticket?nonceStr=weread` with the native WeRead UA.
2. `GET https://open.weixin.qq.com/connect/sdk/qrconnect` using the returned signature/timeStamp, appid `wxab9b71ad2b90ff34`, noncestr `weread`, and **only** `scope=snsapi_userinfo`.
3. Poll `https://long.open.weixin.qq.com/connect/l/qrconnect?f=json&uuid=...`.404 means scanned;405 includes the one-time authorization code;402/403 stop.
4. Exchange it using `/login`; save only credential/device fields privately. Do not copy a whole private login response to an export or show its values.
5. A new session may need minimal `POST /mobileSync` body `{"inBackground":0}` before historical reads. Discard the response. Do not add unrelated chat/friend sync payloads.

Authenticated native requests use the session's vid/accessToken/deviceId and skey (accessToken fallback). The Cookie header is constructed from **this ordinary native login result**, not extracted from a browser. Public article/image downloads receive none of these credentials.

On HTTP401 or errcode -2012, stop and request fresh QR authorization. Other nonzero codes, HTTP499, or malformed data also stop; do not infer that every error means the account expired. Preserve HTTP status and error code without dumping private response bodies.

## Index and authoritative original links

The seed public HTML supplies nickname and base64 `biz`. Decode its decimal value as a string to form `MP_WXS_<decimal>`; retain full identifiers without numeric rounding.

- First page: `/mp/chapters?bookId=...&count=50&synckey=0` (no offset).
- Later pages: `/mp/chapters?bookId=...&count=50&offset=N` (no synckey).
- Advance N by received row count, not a hardcoded page size; retain overlap records in raw page evidence, dedupe by reviewId in the index.
- Short pages (e.g.49/47) can precede more history. Require two low-frequency empty responses. A page containing only duplicates stops as uncertain, not exhausted.
- `GET /review/single?reviewId=...&commentsCount=0&likesCount=0` yields `review.mpInfo.doc_url`, `mp_name`, title, time, payType, content. Validate the publisher and canonical URL; remove non-public/auth query fields.
- `mpInfo.content` is an abstract. It is never substituted for a missing article body.
- Canonical identity is exact `__biz:mid:idx`; confirm it again from the public page's biz/mid/idx. Never transform `~` by guessing.

Index createTime and original publication time are distinct fields. Prefer validated original time in reading exports, preserving indexCreateTime for audit.

## Output

`历史目录.json`: feed identity, pagination ledger, deduplicated index, checkpoint offset, stopping reasons. `history-pages/`: exact page response evidence. `正文归档状态.json`: per-review resolution/body state and retry history. `采集结果.json`: all-item coverage summary. `检索结果.json`: selected keyword matches. `正文语料.jsonl`: all items with body or null, separately labeled abstracts, paid scope, source URL, local files. CSV and Markdown indexes include gaps. `raw/` is gzipped public HTML, not a credential cache.

`historyComplete` deliberately stays false: API-visible exhaustion does not prove all original historical publications. `sourceHistoryExhausted` describes only the observed index. `attemptedBodyCount` excludes index-only and unattempted records; successful files must be distinguished from failed requests.

`verify` checks local files, source identity, body structure, script removal, image signatures/path containment, and page continuity. It does not validate the author's financial claims, prove semantic completeness, or fully decode every image. A Pillow decode pass can be added for image-intensive archives. Image failures are reported separately from structural issues.

## Testing and evidence

Run `npm test` in the skill directory. Tests use hand-written fixtures, injected native HTTP responses and temporary local files; they do not need real credentials or contact WeChat. A real archive from the preceding direct-API probe contained333 canonical items (2025-07-24 to2026-10-18),209 public bodies,39 paid previews, and85 remaining body gaps.532 images decoded successfully. These are historical observations of that probe, not an end-to-end live guarantee of the newly packaged CLI.

The wrapper stops at the first captcha. A later explicit resume retries missing technical failures, not already saved bodies or consistently unavailable/paid-metadata-only items. For a fresh index of new publications use a new archive directory; reusing one means resuming its existing snapshot, not an incremental subscription service.

Saved bodies with image failures are an exception: explicit resume reuses their gzip source and existing image cache to repair missing images without a new article GET. A 429 on any image propagates to the stop rule. Canonical aliases have status duplicate and duplicateOf; their body stays null rather than repeating the same text. Resolution failures stop immediately because authoritative identity or session validity is uncertain.

Primary implementation reference consulted: [weread-omni public-accounts resource](https://github.com/teng-lin/weread-omni/blob/main/src/api/resources/public-accounts.ts). The paging and short-page termination behavior here was verified separately rather than copied blindly. The older relay workflow is mapped in [source-map.md](source-map.md).
