"""LINE 接頭測試（不連真的 LINE、不需要金鑰）：自己開一個假 LINE，再開 server.py --test 打它。

涵蓋：/health、驗簽失敗、群組隔離、LINE 重送、API 回覆失敗不影響 200、/table 格式。
"""
import base64
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SECRET = "unit-test-secret"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeLine(http.server.BaseHTTPRequestHandler):
    calls = []
    fail_reply = False

    def log_message(self, *a):
        pass

    def _do(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n) if n else b""
        FakeLine.calls.append((self.command, self.path, dict(self.headers), body))
        if "/message/reply" in self.path and FakeLine.fail_reply:
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        out = b"{}"
        if "/member/" in self.path or "/profile/" in self.path:
            out = json.dumps({"displayName": "測試者"}).encode()
        elif "/content" in self.path:
            out = b"fakebytes"
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = _do


@pytest.fixture(scope="module")
def env():
    mock_port, port = free_port(), free_port()
    mock = http.server.ThreadingHTTPServer(("127.0.0.1", mock_port), FakeLine)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    e = {**os.environ, "LINE_CHANNEL_SECRET": SECRET, "LINE_CHANNEL_ACCESS_TOKEN": "tok",
         "PORT": str(port), "WEBHOOK_URL": f"http://127.0.0.1:{port}/callback"}
    proc = subprocess.Popen([sys.executable, "-X", "utf8", "server.py", "--test", "--mock",
                             f"http://127.0.0.1:{mock_port}"], cwd=ROOT, env=e,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
            break
        except Exception:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    mock.shutdown()


def post(base, payload, secret=SECRET):
    raw = json.dumps(payload).encode()
    sig = base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()
    req = urllib.request.Request(base + "/callback", raw, {"X-Line-Signature": sig})
    try:
        return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as ex:
        return ex.code


def text_event(eid, group, text="hi", user="U1"):
    return {"events": [{"type": "message", "webhookEventId": eid, "replyToken": "rt-" + eid,
                        "timestamp": 1700000000000, "source": {"type": "group", "groupId": group, "userId": user},
                        "message": {"type": "text", "id": "m" + eid, "text": text}}]}


def replies():
    return [c for c in FakeLine.calls if "/message/reply" in c[1]]


def test_health(env):
    assert json.load(urllib.request.urlopen(env + "/health")) == {"ok": True, "contract": "1.0"}


def test_bad_signature_400_and_no_reply(env):
    FakeLine.calls.clear()
    assert post(env, text_event("e1", "G1"), secret="wrong") == 400
    assert replies() == []


def test_reply_has_bearer_and_kind_header(env):
    FakeLine.calls.clear()
    assert post(env, text_event("e2", "G1", text="/結單")) == 200
    (_, _, headers, body), = replies()
    assert headers["Authorization"] == "Bearer tok"
    assert headers["X-Order-Bot-Kind"] == "summary"
    assert json.loads(body)["messages"][0]["type"] == "text"


def test_redelivery_counts_once(env):
    FakeLine.calls.clear()
    post(env, text_event("dup", "G2", text="/結單"))
    post(env, text_event("dup", "G2", text="/結單"))
    assert len(replies()) == 1          # 假核心去重；server 正確傳入同一個 Event.id


def test_groups_have_separate_state(env):
    FakeLine.calls.clear()
    post(env, text_event("same", "GA", text="/結單"))
    post(env, text_event("same", "GB", text="/結單"))   # 不同群組、同 id：各自獨立，不被另一群去重
    assert len(replies()) == 2


def test_reply_api_failure_still_200(env):
    FakeLine.fail_reply = True
    try:
        assert post(env, text_event("f1", "G3", text="/結單")) == 200
    finally:
        FakeLine.fail_reply = False


def test_table_is_json_list(env):
    data = json.load(urllib.request.urlopen(env + "/table?group=G1"))
    assert isinstance(data, list)
    assert json.load(urllib.request.urlopen(env + "/table?group=none")) == []
