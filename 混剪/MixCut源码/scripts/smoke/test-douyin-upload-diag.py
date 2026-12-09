"""Offline regression for sidecar/diag_douyin_upload.py and the transfer evidence in publish_events.

A local server stands in for the creator page, vod.bytedanceapi.com, three *.vodupload.com nodes and a
monitor endpoint. Chromium maps those names to 127.0.0.1, so the probe's real host filters are exercised.
Each scenario must reach the expected verdict with zero submissions and no secret in the report.

Run with the installed release's Python (it provides Patchright and the bundled Chromium):
  & "$r\\venv\\Scripts\\python.exe" scripts\\smoke\\test-douyin-upload-diag.py
"""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sidecar"))
import diag_douyin_upload as diag  # noqa: E402

SECRET = "SECRETTOKENabcdefghijklmnopqrstuvwxyz0123456789"
PART = 1 << 20
# Plain string concatenation keeps the page and Worker sources free of nested template literals.
PAGE = """<!doctype html><meta charset="utf-8"><div class="long-card-test"><span id="pct"></span><p id="msg"></p>
<input type="file" class="upload-btn-input"></div>
<script type="text/plain" id="worker">
var gw = function (h, port) { return 'http://' + h + '.vodupload.com:' + port + '/upload/v1/tos-cn-v-0000/' + 'x'.repeat(24); };
var post = function (u, b) { return fetch(u, {method: 'POST', body: b}).then(function (r) { return r.json(); }); };
onmessage = async function (e) {
  var file = e.data.file, port = e.data.port;
  try {
    await post(gw('tos-a', port) + '?phase=init&uploadmode=part&X-Amz-Signature=%SECRET%', 'init');
    var parts = Math.ceil(file.size / %PART%);
    for (var i = 0; i < parts; i++) {
      var r = await post(gw('tos-b', port) + '?phase=transfer&part_number=' + (i + 1), file.slice(i * %PART%, (i + 1) * %PART%));
      if (r.code !== 2000) throw new Error('code ' + r.code);
      postMessage({pct: Math.round((i + 1) / parts * 99)});
    }
    await post(gw('tos-c', port) + '?phase=finish', 'parts');
    postMessage({done: true});
  } catch (err) { postMessage({error: String(err)}); }
};
</script>
<script>
var PORT = location.port;
function show(pct, text) { document.querySelector('#pct').textContent = pct; document.querySelector('#msg').textContent = text; }
function fail() { show('', '上传失败'); var b = document.createElement('button'); b.textContent = '重新上传'; document.body.append(b); }
function report(stage, err) {
  navigator.sendBeacon('http://mon.zijieapi.com:' + PORT + '/monitor_browser/collect/batch/',
    JSON.stringify({list: [{ev_type: 'custom', payload: {name: 'vcloud_upload', stage: stage, errCode: err, token: '%SECRET%'}}]}));
}
document.querySelector('input').onchange = async function (e) {
  var file = e.target.files[0]; show('0%', '');
  await fetch('http://vod.bytedanceapi.com:' + PORT + '/?Action=ApplyUploadInner&Version=2020-11-19&SpaceName=x');
  report('apply', 0);
  var src = document.querySelector('#worker').textContent, w;
  try { w = new Worker(URL.createObjectURL(new Blob([src], {type: 'text/javascript'}))); }
  catch (err) { report('worker', 'csp'); return fail(); }
  w.onerror = function () { report('worker', 'error'); fail(); };
  w.onmessage = async function (m) {
    if (m.data.pct) return show(m.data.pct + '%', '');
    if (m.data.error) { report('transfer', 'net'); return fail(); }
    var r = await fetch('http://vod.bytedanceapi.com:' + PORT + '/?Action=CommitUploadInner&Version=2020-11-19',
                        {method: 'POST', body: '{}'}).then(function (r) { return r.json(); });
    if (r.ResponseMetadata.Error) { report('commit', r.ResponseMetadata.Error.CodeN); return fail(); }
    show('100%', ''); var b = document.createElement('button'); b.textContent = '重新上传';
    document.querySelector('.long-card-test').append(b);
  };
  w.postMessage({file: file, port: PORT});
};
</script>""".replace("%SECRET%", SECRET).replace("%PART%", str(PART))


class Mock(BaseHTTPRequestHandler):
    mode = "ok"
    transfers = 0

    def log_message(self, *args):
        pass

    def reply(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Tt-Logid", "20261127test0001")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        host = self.headers["Host"].split(":")[0]
        if host.startswith("creator"):
            Mock.mode = parse_qs(urlsplit(self.path).query)["mode"][0]
            Mock.transfers = 0
            # "stealth"/"plain" serve Douyin's real enforced shape: reporting only, no script-src or worker-src.
            csp = {"csp": "worker-src 'self'", "stealth": "report-uri /csp-report", "plain": "report-uri /csp-report"}.get(
                Mock.mode, "worker-src 'self' blob:")
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", csp)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.reply({"ResponseMetadata": {"RequestId": "r"}, "Result": {"InnerUploadAddress": {}}})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_POST(self):
        host = self.headers["Host"].split(":")[0]
        size = int(self.headers.get("Content-Length", 0))
        self.rfile.read(size)
        query = parse_qs(urlsplit(self.path).query)
        if host.startswith("mon."):
            return self.reply({})
        if host == "vod.bytedanceapi.com":
            if Mock.mode == "reject":
                return self.reply({"ResponseMetadata": {"Error": {"Code": "InvalidParameter", "CodeN": 100009}}})
            return self.reply({"ResponseMetadata": {"RequestId": "r"}, "Result": {"Results": []}})
        if query.get("phase") == ["transfer"]:
            Mock.transfers += 1
            if Mock.mode == "netfail" and Mock.transfers >= 2:
                self.connection.shutdown(2)  # Dropped mid-request: Chromium reports ERR_EMPTY_RESPONSE.
                return
        self.reply({"code": 2000, "message": "Success", "data": {}})


async def scenario(api, port, mode, video, folder):
    import publish_events as events
    import importlib
    importlib.reload(events)  # Fresh hooks per scenario.
    probe = diag.Probe(video.stat().st_size)
    diag.install_hooks(events, probe, settle=1.5)
    events.screenshot = folder / f"{mode}.png"
    browser = await api.chromium.launch(headless=True, channel="chromium", args=[  # The headless shell ignores --no-proxy-server.
        # A document Patchright fulfils itself has no address, so Chromium would treat the mock's 127.0.0.1
        # endpoints as a private network reached from a public page. Test browser only.
        "--disable-features=BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessForWorkers,LocalNetworkAccessChecks",
        "--no-proxy-server", f"--host-resolver-rules=MAP *.vodupload.com 127.0.0.1, MAP vod.bytedanceapi.com 127.0.0.1, "
                             f"MAP mon.zijieapi.com 127.0.0.1, MAP creator.mock.test 127.0.0.1"])
    try:
        page = await browser.new_page()
        if mode == "stealth":
            # What upstream set_init_script does. Patchright then rewrites the document CSP.
            await page.context.add_init_script("void 0")
        message = ""
        try:
            async with events.record_page(page):
                await page.goto(f"http://creator.mock.test:{port}/upload?mode={mode}")
                await page.locator("input.upload-btn-input").set_input_files(str(video))
                await events.wait_for_douyin_upload(page, stall_seconds=20)
        except diag.DiagStop:
            pass
        except RuntimeError as exc:
            message = str(exc)
        report = probe.report()
        return report, probe.page_outcome, events
    finally:
        await browser.close()


async def main():
    from patchright.async_api import async_playwright
    server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    expected = {"ok": "OK", "csp": "A", "netfail": "B", "reject": "C", "stealth": "A", "plain": "OK"}
    results = {}
    with tempfile.TemporaryDirectory(prefix="mixcut-diag-") as tmp:
        folder = Path(tmp)
        video = folder / "fixture.mp4"
        video.write_bytes(os.urandom(3 * PART + 12345))
        async with async_playwright() as api:
            for mode, verdict in expected.items():
                report, outcome, events = await scenario(api, port, mode, video, folder)
                text = json.dumps(report, ensure_ascii=False)
                got = report["verdict"]["class"]
                assert got == verdict, (mode, report["verdict"], outcome)
                assert report["submitClicks"] == 0 and not events.attempted
                assert SECRET not in text, "signed values and report tokens must be redacted"
                assert mode in ("csp", "stealth") or "X-Amz-Signature" in text, (mode, [(r["host"], r["queryKeys"]) for r in report["uploadRequests"]], report["targets"])
                assert (outcome["result"] == "complete") == (mode in ("ok", "plain")), outcome
                if mode == "ok":
                    chunks = [r for r in report["uploadRequests"] if r["query"].get("phase") == "transfer"]
                    assert [r["bodyBytes"] for r in chunks] == [PART, PART, PART, 12345], chunks
                    assert all(r["origin"] == "worker" and r["logid"] == "20261127test0001" for r in chunks)
                    assert any(w["scheme"] == "blob" for w in report["workers"])
                if mode in ("csp", "stealth"):
                    assert report["csp"] and report["csp"][0]["violatedDirective"] == "worker-src", (mode, report["csp"], report["verdict"], report["targets"], outcome)
                    assert report["csp"][0]["isReportOnly"] is False and report["csp"][0]["blockedScheme"] == "blob"
                    assert "上传节点" not in outcome["detail"]
                if mode == "netfail":
                    failed = [r for r in report["uploadRequests"] if r["errorText"]]
                    assert failed and failed[0]["query"]["part_number"] == "2", failed
                    assert "tos-b.vodupload.com net::ERR_" in outcome["detail"], outcome
                if mode == "reject":
                    assert "业务码 100009" in outcome["detail"], outcome
                    commit = [r for r in report["uploadRequests"] if r["query"].get("Action") == "CommitUploadInner"]
                    assert commit[0]["code"] == 100009
                fields = {(m["key"], json.dumps(m["value"])) for m in report["monitorFields"]}
                assert ("stage", '"apply"') in fields, fields
                results[mode] = {"verdict": got, "page": outcome["detail"][:80], "monitorFields": len(fields)}
    server.shutdown()
    results["classifier"] = verify_classifier()
    return results


def verify_classifier():
    """Cases the mock page cannot stage cheaply: a hung chunk and the observed small-request pattern."""
    def request(phase, size, **extra):
        base = {"host": "tos-a.vodupload.com", "method": "POST", "query": {"phase": phase}, "bodyBytes": size, "status": 200, "code": 2000,
                "finishedAt": 1.0, "failedAt": None, "pending": False}
        return {**base, **extra}
    base = {"chunkThresholdBytes": PART, "csp": [], "workers": [{"scheme": "blob"}], "pageOutcome": {"result": "failed"}}
    hung = dict(base, uploadRequests=[request("init", 44), request("transfer", PART, finishedAt=None, pending=True, status=None, code=None)])
    small = dict(base, uploadRequests=[request("init", 44)] + [request("", n) for n in (43044, 8833, 14774, 26662, 53928)])
    report_only = dict(small, csp=[{"violatedDirective": "worker-src", "isReportOnly": True}])
    assert diag.classify(hung)["class"] == "B"
    assert diag.classify(small)["class"] == "A" and diag.classify(report_only)["class"] == "A"
    assert diag.classify(report_only)["facts"]["enforcedWorkerCsp"] == 0
    return "hung chunk → B, small requests only → A, report-only CSP not counted as blocking"


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), ensure_ascii=False))
