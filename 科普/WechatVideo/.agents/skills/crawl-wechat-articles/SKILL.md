---
name: crawl-wechat-articles
description: Use when collecting, searching, archiving, or resuming a WeChat Official Account's public historical articles (微信公众号历史文章、推文正文、关键词检索), or troubleshooting an existing WeWe RSS archive. Not for WeChat Channels videos or private chats.
---

# Crawl public WeChat articles

Default to the bundled WeRead direct CLI. It needs ordinary WeRead QR login, not an Official Account backend, browser cookies, a dashboard, or an intercepting proxy. Upstream endpoints are unofficial and can change.

## Prepare and authenticate

Resolve resources relative to this skill. Node.js >=20.19 is required. Once after installation, run `npm.cmd ci --ignore-scripts --no-audit --no-fund` in the skill directory (use `npm ci` off Windows).

```powershell
$cli = '<skill-root>\scripts\weread_cli.mjs'
node $cli status
node $cli login
```

Show the `qrFile` emitted by `login`, then wait for ordinary user confirmation. Session data is kept outside the skill/export folders under `$CODEX_HOME/private/crawl-wechat-articles` (default `~/.codex/private/...`). Never print it. `status` is local configuration status, not proof of a live session. `logout` removes local credentials only.

## Collect and resume

Start with a public article belonging to the intended account:

```powershell
node $cli identify --url 'https://mp.weixin.qq.com/s/...'
node $cli crawl --url 'https://mp.weixin.qq.com/s/...' --out '<archive-directory>'
```

For index-only collection use `sync-history`. Reuse the same output directory to continue checkpoints; saved bodies are skipped. After a stop, resume only when normal access has recovered and the user chooses to continue:

```powershell
node $cli crawl --out '<archive-directory>' --resume
node $cli export --out '<archive-directory>' --keyword '青苗讲师团' --scope body
node $cli verify --out '<archive-directory>'
```

Run `help` for limits and paths. An output lock prevents simultaneous writers. After a crash, confirm the old process has ended before removing its `.archive.lock`.

## Correctness and stopping rules

- Keep history requests >=75 seconds apart. A short nonempty page is not the end; require two separate empty checks. `synckey` is not a paging offset. Deduplicate index entries by `reviewId` and articles by `biz:mid:idx`.
- A `reviewId` suffix is not necessarily a valid WeChat short URL (notably `~`). Resolve the authoritative original URL; verify account name, biz, and body identity. A failed candidate link is not deletion evidence.
- Preserve public paid previews separately from free bodies. API `mpInfo.content` is an abstract, not full text. No paid entitlement or captcha bypass.
- Stop immediately on captcha/rate limits, or after three consecutive technical body failures. Do not rotate accounts, change proxy scope, or repeatedly restart to defeat restrictions.
- Read the resulting `采集结果.json` and `完整性核验.json`. Report index count/date range, public bodies, paid previews, missing/unattempted items, image failures, and file paths separately. A traversed WeRead index never proves coverage of deleted or unindexed WeChat posts.

`正文语料.jsonl` contains all index items; absent bodies are `null`, with abstracts and access status separately labeled. `文章索引.md`, CSV, local HTML/Markdown/text, images, and gzipped public-source snapshots support reading and audit. Keyword matches use visible body text, not abstracts; title scope is separate.

Read [direct-api.md](references/direct-api.md) for API failures, paging details, schemas, or offline replay tests.

## Legacy WeWe RSS mode

Existing users can still run `node scripts/wewe_cli.mjs ...`. Only prepare/start that backend when the user specifically needs the legacy workflow; stop it at handoff. Read [source-map.md](references/source-map.md) before operating it. A failed relay cannot be repaired by endlessly restarting local RSS; use direct mode if appropriate, with a fresh ordinary QR authorization when necessary.

Do not commit sessions, login QR images, logs, caches, downloaded articles, or private account data. This skill does not install root certificates, intercept app traffic, or access private chats.
