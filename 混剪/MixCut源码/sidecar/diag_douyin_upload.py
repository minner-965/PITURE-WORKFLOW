"""Upload-only Douyin diagnosis. It never submits a post.

The run reuses the installed release (pinned social-auto-upload with MixCut's patches,
the bundled Chromium and the stored account session) and this folder's publish_events.
It stops right after the upload card reports a result and records, through a CDP
session, only redacted fields: stages, codes, byte counts, URL schemes and key names.

Patchright drops flattened child-session messages for sessions it did not create, so
Worker and iframe targets are auto-attached in non-flat mode and their Network domain
is driven through Target.sendMessageToTarget. Coverage is the same as flatten=true.

Example (PowerShell, from the repository root):
  $r = "$env:LOCALAPPDATA\\MixCut\\sidecar\\releases\\$(Get-Content $env:LOCALAPPDATA\\MixCut\\sidecar\\current.txt)"
  & "$r\\venv\\Scripts\\python.exe" sidecar\\diag_douyin_upload.py --account <id> --file <mp4> --title <title>
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qsl, urlsplit

HERE = Path(__file__).resolve().parent
# Query values worth keeping. Signatures, tokens, upload ids and object keys are dropped.
QUERY_VALUES = {"phase", "part_number", "partnumber", "part_offset", "offset", "size", "action", "version",
                "filetype", "uploadmode", "chunk", "chunks", "stage", "parts"}
MONITOR_HINT = re.compile(r"(^|\.)(mon|mcs|log|slardar|apm|tea)[\w-]*\.|zijieapi|snssdk|collect|report|monitor|/batch|/list", re.I)
UPLOAD_HINT = re.compile(r"upload|vod|tos|vcloud|transfer", re.I)
FIELD_WORDS = {"stage", "err", "error", "errno", "errcode", "errmsg", "code", "phase"}


def field_hint(key):
    """Whole words only: encodedBodySize or workerRouterEvaluationStart are not error fields."""
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", str(key))]
    return str(key).lower() in FIELD_WORDS or any(w in FIELD_WORDS for w in words)
SDK_SCRIPT_HINT = re.compile(r"upload|vod|tos|vcloud|veuploader|ttuploader", re.I)


def is_upload_host(host):
    return host.endswith(".vodupload.com") or host == "vod.bytedanceapi.com"


def scheme_of(url):
    if not url:
        return ""
    if ":" not in url:
        return url  # Audits reports keywords such as "blob", "inline" or "eval".
    return url.split(":", 1)[0].lower()


def script_label(url):
    """Origin plus the script's file name; queries and directory hashes are dropped."""
    try:
        u = urlsplit(url)
    except ValueError:
        return ""
    if u.scheme in ("http", "https"):
        return f"{u.scheme}://{u.hostname}/…/{u.path.rsplit('/', 1)[-1]}"
    return u.scheme


def path_template(path):
    return re.sub(r"[^/]{17,}", "{id}", path) or "/"


def safe_value(value):
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    text = str(value).strip()
    if re.match(r"https?://", text):
        return scheme_of(text) + "://" + (urlsplit(text).hostname or "")
    if len(text) <= 64 and not re.search(r"[A-Za-z0-9+/=_-]{24,}", text):
        return text
    return f"<redacted {len(text)} chars>"


def body_length(params):
    request = params.get("request", {})
    entries = request.get("postDataEntries") or []
    if entries:
        total = 0
        for entry in entries:
            data = entry.get("bytes", "")
            total += len(data) * 3 // 4 - data[-2:].count("=")
        return total
    if "postData" in request:
        return len(request["postData"].encode("utf-8"))
    return None


def header(headers, name):
    for key, value in (headers or {}).items():
        if key.lower() == name:
            return value
    return None


class DiagStop(Exception):
    """Raised after the upload card reports its result so the upstream flow never reaches publishing."""


class Probe:
    def __init__(self, file_size, chunk_min=1 << 20):
        self.file_size = file_size
        self.chunk_min = min(file_size, chunk_min) if file_size else chunk_min
        self.t0 = time.monotonic()
        self.started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.session = None
        self.requests = {}
        self.extra_length = {}  # ExtraInfo can arrive first, and on the page session for Worker requests.
        self.targets = {}
        self.csp = []
        self.other_issues = {}
        self.monitor = {}
        self.monitor_unparsed = 0
        self.page_outcome = None
        self.submit_attempts = 0
        self.ended_at = None
        self.pw = {}
        self._ids = 0
        self._child_calls = {}
        self._tasks = set()

    def now(self):
        return round(time.monotonic() - self.t0, 3)

    def _spawn(self, coroutine):
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def send(self, sid, method, params=None):
        if not sid:
            return await self.session.send(method, params or {})
        self._ids += 1
        future = asyncio.get_running_loop().create_future()
        self._child_calls[(sid, self._ids)] = future
        message = json.dumps({"id": self._ids, "method": method, "params": params or {}})
        await self.session.send("Target.sendMessageToTarget", {"sessionId": sid, "message": message})
        return await asyncio.wait_for(future, 10)

    async def attach(self, page):
        page.on("request", self._pw_request)
        page.on("response", self._pw_response)
        page.on("requestfinished", self._pw_finished)
        page.on("requestfailed", self._pw_failed)
        self.session = await page.context.new_cdp_session(page)
        on = self.session.on
        for name in ("Network.requestWillBeSent", "Network.requestWillBeSentExtraInfo", "Network.responseReceived",
                     "Network.responseReceivedExtraInfo", "Network.loadingFinished", "Network.loadingFailed",
                     "Target.attachedToTarget", "Target.detachedFromTarget", "Audits.issueAdded"):
            on(name, (lambda n: lambda p: self.event("", n, p))(name))
        on("Target.receivedMessageFromTarget", self._child_message)
        await self.session.send("Network.enable", {"maxPostDataSize": 65536})
        await self.session.send("Audits.enable")
        await self.session.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": False})

    def _child_message(self, params):
        sid = params.get("sessionId", "")
        try:
            message = json.loads(params.get("message", "{}"))
        except ValueError:
            return
        future = self._child_calls.pop((sid, message.get("id")), None)
        if future is not None:
            if not future.done():
                if "error" in message:
                    future.set_exception(RuntimeError(message["error"].get("message", "cdp error")))
                else:
                    future.set_result(message.get("result", {}))
        elif "method" in message:
            self.event(sid, message["method"], message.get("params", {}))

    def event(self, sid, method, p):
        try:
            getattr(self, "_on_" + method.replace(".", "_"), lambda *_: None)(sid, p)
        except Exception as exc:  # A diagnostic must keep collecting after one odd event.
            self.other_issues["probeError:" + type(exc).__name__] = self.other_issues.get("probeError:" + type(exc).__name__, 0) + 1

    # Targets ---------------------------------------------------------------
    def _on_Target_attachedToTarget(self, sid, p):
        info = p.get("targetInfo", {})
        child = p.get("sessionId", "")
        self.targets[child] = {"type": info.get("type"), "scheme": scheme_of(info.get("url", "")),
                               "attachedAt": self.now(), "detachedAt": None, "parent": "page" if not sid else "child"}
        if not sid:  # Only direct children are reachable through the non-flat channel.
            self._spawn(self._enable_child(child))

    async def _enable_child(self, child):
        try:
            await self.send(child, "Network.enable", {"maxPostDataSize": 65536})
            if self.targets[child]["type"] in ("iframe", "page"):
                await self.send(child, "Audits.enable")
            self.targets[child]["network"] = True
        except Exception:
            self.targets[child]["network"] = False
        finally:
            # Targets start paused so their first request is not missed; resume them in every case.
            try:
                await self.send(child, "Runtime.runIfWaitingForDebugger")
            except Exception:
                pass

    def _on_Target_detachedFromTarget(self, sid, p):
        target = self.targets.get(p.get("sessionId", ""))
        if target:
            target["detachedAt"] = self.now()

    # Network ---------------------------------------------------------------
    def _on_Network_requestWillBeSent(self, sid, p):
        request = p["request"]
        u = urlsplit(request["url"])
        host = (u.hostname or "").lower()
        key = p["requestId"]
        if is_upload_host(host):
            if key in self.requests:  # A redirect reuses the id; keep the first hop.
                return
            origin = self.targets.get(sid, {}).get("type", "page") if sid else "page"
            self.requests[key] = self.new_entry(sid, origin, request["url"], request["method"], body_length(p))
            if self.requests[key]["bodyBytes"] in (None, 0) and key in self.extra_length:
                self.requests[key]["bodyBytes"] = self.extra_length[key]
        elif request["method"] in ("POST", "PUT") or u.query:
            if MONITOR_HINT.search(host + u.path):
                self._spawn(self._read_monitor(sid, p, host))

    def new_entry(self, sid, origin, url, method, body):
        u = urlsplit(url)
        query = parse_qsl(u.query, keep_blank_values=True)
        return {
            "sid": sid, "_url": url, "t": self.now(), "origin": origin,
            "host": (u.hostname or "").lower(), "path": path_template(u.path), "method": method,
            "queryKeys": sorted({k for k, _ in query}),
            "query": {k: safe_value(v) for k, v in query if k.lower() in QUERY_VALUES},
            "bodyBytes": body, "status": None, "remoteFamily": None, "code": None,
            "message": None, "logid": None, "finishedAt": None, "failedAt": None, "errorText": None,
            "canceled": None, "blockedReason": None,
        }

    # Patchright's own network view ------------------------------------------
    # Patchright resumes new Workers itself, so a Worker's first request can precede the probe's
    # Network.enable on that target. The driver's events always cover Worker traffic; requests the
    # CDP view missed are filled in from them when the report is built.
    def _pw_request(self, request):
        host = (urlsplit(request.url).hostname or "").lower()
        if is_upload_host(host):
            self.pw[id(request)] = {"request": request, "t": self.now(), "status": None, "code": None, "message": None,
                                    "logid": None, "finishedAt": None, "failedAt": None, "errorText": None, "bodyBytes": None}

    async def _pw_response(self, response):
        item = self.pw.get(id(response.request))
        if item:
            item["status"] = response.status
            item["logid"] = (await response.all_headers()).get("x-tt-logid")
            try:
                data = await response.json()
                if isinstance(data, dict) and "code" in data:
                    item["code"], item["message"] = safe_value(data["code"]), safe_value(data.get("message"))
                elif isinstance(data, dict) and isinstance(data.get("ResponseMetadata"), dict):
                    error = data["ResponseMetadata"].get("Error") or {}
                    item["code"] = safe_value(error.get("CodeN") or error.get("Code") or 0)
                    item["message"] = safe_value(error.get("Code") or ("Result" if "Result" in data else None))
                    item["hasResult"] = "Result" in data
            except Exception:
                pass

    async def _pw_finished(self, request):
        item = self.pw.get(id(request))
        if item:
            item["finishedAt"] = self.now()
            try:
                item["bodyBytes"] = (await request.sizes())["requestBodySize"]
            except Exception:
                pass

    def _pw_failed(self, request):
        item = self.pw.get(id(request))
        if item:
            item.update(failedAt=self.now(), errorText=request.failure)

    def _merge_driver_view(self):
        claimed = set()
        for item in sorted(self.pw.values(), key=lambda i: i["t"]):
            request = item["request"]
            match = next((k for k, r in self.requests.items() if k not in claimed and r["_url"] == request.url
                          and r["method"] == request.method), None)
            if match is not None:
                claimed.add(match)
                entry = self.requests[match]
                for field in ("status", "code", "message", "logid", "bodyBytes", "errorText", "hasResult"):
                    if entry.get(field) in (None, 0) and item.get(field) not in (None, 0):
                        entry[field] = item[field]
                continue
            entry = self.new_entry("", "driver-only", request.url, request.method, item["bodyBytes"])
            entry.update({k: v for k, v in item.items() if k not in ("request",)})
            key = "pw-" + str(id(request))
            self.requests[key] = entry
            claimed.add(key)

    def _on_Network_requestWillBeSentExtraInfo(self, sid, p):
        length = header(p.get("headers"), "content-length")
        if not length:
            return
        self.extra_length[p["requestId"]] = int(length)
        entry = self.requests.get(p["requestId"])
        if entry and entry["bodyBytes"] in (None, 0):
            entry["bodyBytes"] = int(length)

    def _on_Network_responseReceived(self, sid, p):
        entry = self.requests.get(p["requestId"])
        if entry:
            response = p["response"]
            entry["status"] = response.get("status")
            address = response.get("remoteIPAddress", "")
            entry["remoteFamily"] = 6 if ":" in address else 4 if address else None
            entry["logid"] = entry["logid"] or header(response.get("headers"), "x-tt-logid")

    def _on_Network_responseReceivedExtraInfo(self, sid, p):
        entry = self.requests.get(p["requestId"])
        if entry:
            entry["logid"] = entry["logid"] or header(p.get("headers"), "x-tt-logid")

    def _on_Network_loadingFinished(self, sid, p):
        entry = self.requests.get(p["requestId"])
        if entry:
            entry["finishedAt"] = self.now()
            self._spawn(self._read_code(entry["sid"], p["requestId"], entry))

    def _on_Network_loadingFailed(self, sid, p):
        entry = self.requests.get(p["requestId"])
        if entry:
            entry.update(failedAt=self.now(), errorText=p.get("errorText"), canceled=p.get("canceled", False),
                         blockedReason=p.get("blockedReason") or (p.get("corsErrorStatus") or {}).get("corsError"))

    async def _read_code(self, sid, request_id, entry):
        try:
            result = await self.send(sid, "Network.getResponseBody", {"requestId": request_id})
            body = result.get("body", "")
            if result.get("base64Encoded"):
                import base64
                body = base64.b64decode(body).decode("utf-8", "replace")
            data = json.loads(body)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        if "code" in data:  # vodupload gateway: {"code": 2000, "message": "Success", ...}
            entry["code"], entry["message"] = safe_value(data["code"]), safe_value(data.get("message"))
        meta = data.get("ResponseMetadata")
        if isinstance(meta, dict):  # vod.bytedanceapi.com OpenAPI envelope
            error = meta.get("Error") or {}
            entry["code"] = safe_value(error.get("CodeN") or error.get("Code") or 0)
            entry["message"] = safe_value(error.get("Code") or ("Result" if "Result" in data else None))
            entry["hasResult"] = "Result" in data

    # Monitoring reports ----------------------------------------------------
    async def _read_monitor(self, sid, p, host):
        request = p["request"]
        text = request.get("postData")
        if text is None and request.get("hasPostData"):
            try:
                text = (await self.send(sid, "Network.getRequestPostData", {"requestId": p["requestId"]})).get("postData")
            except Exception:
                text = None
        payloads = [dict(parse_qsl(urlsplit(request["url"]).query))]
        if text:
            try:
                payloads.append(json.loads(text))
            except ValueError:
                pairs = parse_qsl(text)
                if pairs:
                    payloads.append(dict(pairs))
                else:
                    self.monitor_unparsed += 1
        for payload in payloads:
            self._scan(host, payload, 0, False)

    def _scan(self, host, node, depth, related):
        if depth > 6:
            return
        if isinstance(node, str) and node[:1] in "{[":
            try:
                node = json.loads(node)
            except ValueError:
                return
        if isinstance(node, list):
            for item in node[:200]:
                self._scan(host, item, depth + 1, related)
        elif isinstance(node, dict):
            related = related or any(UPLOAD_HINT.search(str(k)) or (isinstance(v, str) and len(v) < 80 and UPLOAD_HINT.search(v))
                                     for k, v in node.items())
            for k, v in node.items():
                if related and field_hint(k) and not isinstance(v, (dict, list)):
                    key = (host, str(k), json.dumps(safe_value(v), ensure_ascii=False))
                    if key in self.monitor or len(self.monitor) < 150:
                        self.monitor.setdefault(key, {"firstAt": self.now(), "count": 0})["count"] += 1
                self._scan(host, v, depth + 1, related)

    # Audits ----------------------------------------------------------------
    def _on_Audits_issueAdded(self, sid, p):
        issue = p.get("issue", {})
        code = issue.get("code", "")
        if code == "ContentSecurityPolicyIssue":
            d = issue.get("details", {}).get("contentSecurityPolicyIssueDetails", {})
            source = (d.get("sourceCodeLocation") or {}).get("url", "")
            self.csp.append({"t": self.now(), "violatedDirective": d.get("violatedDirective"),
                             "isReportOnly": d.get("isReportOnly"), "blockedScheme": scheme_of(d.get("blockedURL", "")),
                             "violationType": d.get("contentSecurityPolicyViolationType"),
                             "sourceScript": script_label(source), "fromUploadSdk": bool(SDK_SCRIPT_HINT.search(source)),
                             "target": self.targets.get(sid, {}).get("type", "page") if sid else "page"})
        elif code != "QuirksModeIssue":
            self.other_issues[code] = self.other_issues.get(code, 0) + 1

    # Result ----------------------------------------------------------------
    async def finish(self):
        self.ended_at = self.now()
        if self._tasks:
            await asyncio.wait(list(self._tasks), timeout=5)

    def report(self):
        self._merge_driver_view()
        requests = sorted(self.requests.values(), key=lambda r: r["t"])
        for r in requests:
            r.pop("sid", None)
            r.pop("_url", None)
            r["pending"] = r["finishedAt"] is None and r["failedAt"] is None
        workers = [t for t in self.targets.values() if t["type"] in ("worker", "shared_worker", "service_worker")]
        monitor = [{"host": h, "key": k, "value": json.loads(v), **meta} for (h, k, v), meta in self.monitor.items()]
        report = {
            "startedAt": self.started_at, "endedAt": self.ended_at, "fileBytes": self.file_size,
            "chunkThresholdBytes": self.chunk_min, "pageOutcome": self.page_outcome, "submitClicks": self.submit_attempts,
            "targets": list(self.targets.values()), "workers": workers, "uploadRequests": requests,
            "csp": self.csp, "otherIssues": self.other_issues, "monitorFields": monitor,
            "monitorUnparsed": self.monitor_unparsed,
        }
        report["verdict"] = classify(report)
        return report


def classify(report):
    """A: browser/driver side, B: network path, C: platform side. Inputs are the redacted report only."""
    requests = report["uploadRequests"]
    gateway = [r for r in requests if r["host"].endswith(".vodupload.com")]
    threshold = report["chunkThresholdBytes"]
    phase = lambda r: str(r["query"].get("phase", "")).lower()
    is_commit = lambda r: "Commit" in str(r["query"].get("Action", ""))
    # Preflights carry no business code; they count only when they fail and so block the real call.
    critical = [r for r in requests if phase(r) in ("init", "transfer", "finish") or is_commit(r) or
                (r in gateway and (r["bodyBytes"] or 0) >= threshold)]
    real = [r for r in critical if r["method"] != "OPTIONS"]
    chunks = [r for r in real if r in gateway and (r["bodyBytes"] or 0) >= threshold]
    finish = [r for r in real if phase(r) == "finish"]
    commit = [r for r in real if is_commit(r)]
    is_broken = lambda r: r["failedAt"] is not None or r["pending"] or (r["status"] or 0) >= 400
    broken = [r for r in critical if is_broken(r)]
    side_broken = [r for r in requests if r not in critical and is_broken(r)]
    gateway_errors = [r for r in real if r in gateway and r["code"] not in (None, 2000, "2000")]
    blocked_worker = [c for c in report["csp"] if c["violatedDirective"] == "worker-src" and not c["isReportOnly"]]
    blob_worker_up = any(w["scheme"] == "blob" for w in report["workers"])
    facts = {
        "uploadRequests": len(requests), "gatewayRequests": len(gateway), "largestBodyBytes": max([r["bodyBytes"] or 0 for r in gateway], default=0),
        "chunkRequests": len(chunks), "chunkBytes": [r["bodyBytes"] for r in chunks], "finishRequests": len(finish),
        "commitRequests": len(commit), "criticalFailedOrPending": len(broken), "auxiliaryFailedOrPending": len(side_broken),
        "gatewayBusinessErrors": len(gateway_errors), "enforcedWorkerCsp": len(blocked_worker), "blobWorkerStarted": blob_worker_up,
        "transferUploadedBytes": sum((r["bodyBytes"] or 0) for r in chunks if r["finishedAt"] is not None),
    }
    if blocked_worker and not blob_worker_up:
        return {"class": "A", "reason": "处理文件的 Worker 被 CSP 拦截（worker-src 强制生效），未创建", "facts": facts}
    if not chunks:
        return {"class": "A", "reason": f"上传节点未收到 ≥{threshold} 字节的分片请求，浏览器未发出媒体数据", "facts": facts}
    if broken or gateway_errors:
        return {"class": "B", "reason": "分片已发出，但分片 / finish / 提交请求失败、被中断或未结束", "facts": facts}
    commit_ok = commit and all(r["code"] in (0, None, "0") and r.get("hasResult") for r in commit)
    finish_ok = finish and all(r["code"] in (2000, "2000") for r in finish)
    if finish_ok and not commit_ok:
        return {"class": "C", "reason": "分片和 finish 均成功，提交媒体被平台拒绝或未完成", "facts": facts}
    if finish_ok and commit_ok and (report.get("pageOutcome") or {}).get("result") == "complete":
        return {"class": "OK", "reason": "分片、finish 和提交均成功，页面显示上传完成", "facts": facts}
    if side_broken:
        return {"class": "B", "reason": "分片已发出，辅助请求失败且未见完整的 finish / 提交", "facts": facts}
    return {"class": "?", "reason": "分片成功但未见 finish / 提交记录，证据不足", "facts": facts}


def install_hooks(events, probe, settle=8.0):
    """Wrap publish_events so the patched upstream flow stops right after the upload result."""
    original_record, original_wait = events.record_page, events.wait_for_douyin_upload

    @asynccontextmanager
    async def record_page(page):
        await probe.attach(page)
        async with original_record(page):
            yield

    async def wait_for_douyin_upload(page, stall_seconds=180):
        try:
            await original_wait(page, stall_seconds)
            probe.page_outcome = {"result": "complete", "detail": ""}
        except RuntimeError as exc:
            probe.page_outcome = {"result": "failed", "detail": str(exc)[:200]}
        await asyncio.sleep(settle)  # Late monitor batches and trailing requests.
        await probe.finish()
        raise DiagStop()

    async def submit_once(button):
        probe.submit_attempts += 1
        raise DiagStop("submission blocked in diagnosis")

    events.record_page, events.wait_for_douyin_upload, events.submit_once = record_page, wait_for_douyin_upload, submit_once


def default_release():
    root = Path(os.environ["LOCALAPPDATA"]) / "MixCut" / "sidecar"
    return root / "releases" / (root / "current.txt").read_text(encoding="utf-8").strip()


async def run_upstream(args, probe):
    import contextlib
    with open(os.devnull, "w", encoding="utf-8") as quiet, contextlib.redirect_stdout(quiet):
        import sau_cli
        from loguru import logger
        logger.remove()
        import publish_events as events
        events.direct_connection = args.direct
        events.screenshot = args.out.with_suffix(".png")
        install_hooks(events, probe, args.settle)
        if args.without_init_script:
            # Same change as apply_patches.patch_video: no stealth init script, so Patchright leaves the CSP alone.
            import uploader.douyin_uploader.main as douyin
            async def unchanged(context):
                return context
            douyin.set_init_script = unchanged
        request = sau_cli.DouyinVideoUploadRequest(
            account_name=args.account, video_file=args.file.resolve(), title=args.title, description="",
            tags=[], publish_date=0, headless=False)
        try:
            await asyncio.wait_for(sau_cli.upload_video(request), args.timeout)
        except DiagStop:
            pass
        except TimeoutError:
            probe.page_outcome = probe.page_outcome or {"result": "timeout", "detail": f"{args.timeout}s"}
            await probe.finish()
        except Exception as exc:
            probe.page_outcome = probe.page_outcome or {"result": "error", "detail": type(exc).__name__ + ": " + str(exc)[:160]}
            await probe.finish()
        return events.attempted


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", type=Path, default=None)
    parser.add_argument("--account", required=True)
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--sha256", default="")
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("--without-init-script", action="store_true",
                        help="verify the patch_video fix against an installed release that predates it")
    parser.add_argument("--chunk-min", type=int, default=1 << 20)
    parser.add_argument("--settle", type=float, default=8.0)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--out", type=Path, default=HERE.parent / "docs" / "验收" / "02-抖音上传诊断.json")
    args = parser.parse_args()
    release = args.release or default_release()
    data = args.file.read_bytes()
    if args.sha256 and hashlib.sha256(data).hexdigest() != args.sha256.lower():
        raise SystemExit("文件指纹与任务不一致")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(release / "browsers")
    os.environ["MIXCUT_SIDECAR_STATE"] = str(release.parent.parent / "state")
    sys.path[:0] = [str(HERE), str(release / "vendor" / "social-auto-upload"), str(release)]
    probe = Probe(len(data), args.chunk_min)
    del data
    attempted = asyncio.run(run_upstream(args, probe))
    report = probe.report()
    report["release"] = release.name
    report["route"] = "direct (--no-proxy-server)" if args.direct else "system proxy"
    report["stealthInitScript"] = not args.without_init_script
    report["upstreamSubmitAttempted"] = bool(attempted)
    assert report["submitClicks"] == 0 and not attempted
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"verdict": report["verdict"], "pageOutcome": report["pageOutcome"], "out": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
