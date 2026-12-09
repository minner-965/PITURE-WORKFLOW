# WeWe RSS 2.6.1 source map

Use this reference when debugging the CLI, adapting another WeWe RSS checkout, or interpreting failures.

## Architecture

- `apps/server/src/trpc/trpc.router.ts`: tRPC procedures used by the dashboard and CLI.
- `apps/server/src/trpc/trpc.service.ts`: WeChat Reading relay calls, account selection, article/history synchronization.
- `apps/server/src/feeds/feeds.controller.ts`: public RSS/Atom/JSON endpoints.
- `apps/server/src/feeds/feeds.service.ts`: metadata/full-text rendering and article HTML retrieval.
- `apps/server/prisma-sqlite/schema.prisma`: `Account`, `Feed`, and `Article` tables.
- `apps/web/src/pages/accounts/index.tsx`: original QR login sequence.
- `apps/web/src/pages/feeds/index.tsx`: original add/update/history sequence.

## Headless API sequence

All tRPC inputs use the v10 envelope `{ "json": input }`. Send `Authorization: <AUTH_CODE>`.

### Login

1. Mutate `platform.createLoginUrl`.
2. Display the returned `scanUrl` as QR.
3. Query `platform.getLoginResult` with `{id: uuid}` until `vid` and `token` are returned.
4. Mutate `account.add` with `{id: String(vid), name: username, token, status: 1}`.

Never print, export, or commit the returned token. `account.list` intentionally excludes tokens.

### Add a public account

1. Mutate `platform.getMpInfo` with a public `https://mp.weixin.qq.com/s/...` URL.
2. Mutate `feed.add` with returned account metadata.
3. Mutate `feed.refreshArticles` with `{mpId}`.

### Historical sync

1. Mutate `feed.getHistoryArticles` with `{mpId}`. It starts an in-process background loop.
2. Query `feed.getInProgressHistoryMp` until the id clears.
3. Query `article.list` or the public JSON feed to verify the count and oldest date.

The relay is rate-limited. Keep `UPDATE_DELAY_TIME` at 60 seconds or more. Do not repeatedly start history sync.

### Metadata and full text

- Metadata: `GET /feeds/{feedId}.json?limit=200&page=1&mode=metadata`
- One body by position: `GET /feeds/{feedId}.json?limit=1&page={position}&mode=fulltext`

Use metadata mode for discovery; full-text mode fetches public WeChat HTML and is slower. Search normalized visible body text, not raw markup, because Chinese characters can be separated by elements or zero-width characters.

## Compatibility patch

The archived 2.6.1 project assumes 20 upstream history articles per page and accepts an empty relay response as final. The current relay returns roughly 50 per page and can intermittently return an empty array for a non-empty page. Apply `wewe-rss-2.6.1-headless.patch` before building to:

- retry empty upstream pages;
- start history at page 2 after the initial 51-item refresh instead of skipping it.

## Failure recovery

`FeedsService.tryGetContent` caches both successful HTML and the failure placeholder in memory. The CLI therefore stores every successful article body in `.body-cache`.

If `failedBodyCount` is non-zero:

1. Stop and restart the backend to clear the in-memory failure cache.
2. Rerun the exact export command.
3. The disk cache reuses successful bodies and requests only missing ones.
4. Repeat until `failedBodyCount` is zero or the same article fails after multiple fresh restarts.

Treat a repeatedly inaccessible article as a reported gap; do not silently claim completeness.

## Security boundary

- Use ordinary QR login and public article URLs.
- Do not extract browser cookies, intercept app traffic, or request a public-account backend login.
- Keep the SQLite database private because it contains WeChat Reading account tokens.
- Do not commit `apps/server/data`, logs, QR files, `.body-cache`, or exported tokens.
