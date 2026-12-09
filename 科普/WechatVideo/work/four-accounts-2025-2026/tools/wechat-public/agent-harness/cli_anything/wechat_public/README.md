---
name: cli-anything-wechat-public
description: Inspect verified local WeChat reader archives and read public article HTML without GUI or login.
---

# WeChat public archive CLI

Executable: `F:/codex/CLI-Anything/.venv/Scripts/cli-anything-wechat-public.exe`. No browser, GUI, client database, cookies or private authentication. Stop requests to a website when it presents verification or rate limiting.

- `--json archive status`: count local reader/body matches and scope statuses.
- `--json archive show --account xiaoma --source-id 2247508448-1`: inspect local official URL, text path and SHA-256; compare frozen digest when one exists.
- `--json article fetch <https-mp-weixin-url>`: ordinary unauthenticated network request; on challenge or paywall it fails, never bypasses. Add `--account <slug> --title <exact-title> --apply` to validate and archive the same successful response in one request; omit `--apply` for validation only.
- `--json archive import-html --account <slug> --url <official-url> --title <exact-title> --html-file <path> --trusted-export`: validate an explicitly trusted official HTML export; add `--apply` to create only new text and reader item. Exact time with timezone, author, account biz, title, original identity, body and configured Beijing range are required. It never replaces existing files; a matching orphan body can be resumed safely. Strong identity is taken from the official canonical URL, and conflicting long-link identity is refused. Run `sync_reader.py` and `queue.py status` separately when authorized to merge results.
- `--batch <directory>` selects an isolated archive for tests. Invocation without command starts a REPL. `--help` exposes current commands.

Imported local HTML is a user-provided trusted export; the CLI validates its metadata but cannot independently establish that the local file came from WeChat. Third-party copies do not establish official provenance. Inspect current collection scope before importing.
- `sources inspect <url>`: inspect supported independent publisher article and discover linked references.
- `sources edition <url> --account <slug>`: capture explicitly labeled independent author edition, never a WeChat original.
- `sources references --input <path>`: audit original links from independent sources; these remain references and never increase WeChat-body counts.

- `sources collect --account <slug> --input <JSON-or-JSONL>`: resume collecting 2026 same-title independent author editions only. It skips old captures and exact URLs in historical restriction records, enforces a minimum 1.3-second interval, checkpoints each result, and stops on any new site restriction. Progress is separate per account and input. Sources remain independent editions, never WeChat originals.

- Add `--retry-network --timeout 45` to `sources collect` to retry ordinary recorded network errors only, no more than three attempts including the first. The original per-URL history remains in the same progress file. Valid local independent edition receipts reconcile an earlier error without networking. Verification, paywall, HTTP 429 and a stopped host are never retried. An interrupted request with unknown outcome is marked for review rather than silently retried.
