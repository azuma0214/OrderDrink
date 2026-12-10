"""LINE 接頭（adapter）雛形：照 contract/webhook.md 寫好的。只多用一個套件：python-dotenv。

放在 repo 最上層（和 bot.py 同一層）。這是**半成品**，你們要把它補完：
  已經寫好（不用動）：設定和金鑰、--test、HTTP 伺服器、/health、/table、驗簽章、
                      每個群組一份 state、呼叫 bot.handle()。
  要你們寫：只有說明、沒有程式的函式，照 contract/webhook.md 寫：
    call_line     對 LINE 送 HTTP 請求（帶 Authorization: Bearer 金鑰），回傳結果
    line_reply    用 reply API 送回覆：一次最多 5 則；X-Order-Bot-Kind 標頭（webhook.md 第 3 節）
    line_name     查顯示名稱（群組成員 API 或個人資料 API）；查過就記在 names
    line_content  下載語音、照片（{DATA}/v2/bot/message/{id}/content），存進 MEDIA，回傳路徑
    get           從 Reply／OrderLine 拿欄位：dataclass 和 dict 都要能用
    to_event      LINE 的訊息事件 → 契約的 Event（id、ts、user、type、text、file）
    to_row        /table 要回傳 OrderLine 的欄位（contract/types.py）：現在寫的是錯的，要改
  寫完的標準：server.py --test 開著，score.py --smoke 的「必過」全部 ✓。

怎麼開：
  1. 填 LINE_CHANNEL_SECRET、LINE_CHANNEL_ACCESS_TOKEN：
     筆電 → 複製 .env.example 成 .env 再填；Colab → 放 Secrets（啟動器會幫你放進環境變數）
  2. 給 score.py 測：  python -X utf8 server.py --test      （回覆改送到 score.py 的模擬 LINE）
     接真的 LINE：     python -X utf8 server.py

它做的事：驗簽章 → 把 LINE 的訊息變成契約的 Event → 呼叫 bot.handle() → 把 Reply 用 LINE 的
reply API 送回群組。點餐邏輯全部在 bot.py，這裡一行都沒有：這就是 ports and adapters。
"""
import argparse
import base64
import dataclasses
import datetime
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import sys
import tempfile
import threading
import traceback
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "tools")]      # bot.py 在這一層；contract/ 在 tools/ 裡
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)   # 每行馬上寫進 server.log

# ── 設定 ──────────────────────────────────────────────────────────────────
p = argparse.ArgumentParser(description="團購機器人的 LINE 接頭")
p.add_argument("--test", action="store_true", help="給 score.py 測：回覆、下載都改送到模擬 LINE")
p.add_argument("--port", type=int, help="不用 .env 的 PORT（例如同一台機器再開一個測試用的）")
p.add_argument("--mock", default="http://127.0.0.1:8766", help="模擬 LINE 的網址（score.py 的 --mock-port）")
args = p.parse_args()

# 金鑰兩種來源（和 L19 一樣）：
#   方法 1：Colab Secrets。Secrets 不會自己變成環境變數：啟動器第 2 格用 userdata.get() 讀出來、
#           放進 os.environ，之後開的 server.py 就讀得到。
#   方法 2：.env 檔（筆電）。load_dotenv 把它讀進環境變數；沒有 .env 也不會出錯。
#   兩邊都有時，環境變數優先：load_dotenv 預設不會蓋掉已經有的值。
try:
    from dotenv import load_dotenv
except ImportError:
    sys.exit("缺 python-dotenv：pip install python-dotenv（也寫進 requirements.txt）")
load_dotenv(HERE / ".env")

SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
if not SECRET or not TOKEN:
    sys.exit("缺 LINE_CHANNEL_SECRET 或 LINE_CHANNEL_ACCESS_TOKEN：\n"
             "  筆電：複製 .env.example 成 .env（和 server.py 同一層）再填\n"
             "  Colab：放進 Secrets，並先執行啟動器第 2 格（把 Secrets 放進環境變數）")
PORT = args.port or int(os.environ.get("PORT", "8000"))
PATH = urllib.parse.urlparse(os.environ.get("WEBHOOK_URL", "http://localhost:8000/callback")).path or "/callback"
if args.test:                                   # score.py 扮演 LINE：所有對 LINE 的呼叫都送給它
    API = DATA = args.mock
else:
    API = os.environ.get("LINE_API_BASE", "https://api.line.me")
    DATA = os.environ.get("LINE_API_DATA_BASE", "https://api-data.line.me")

import bot  # noqa: E402  你們的核心：new_state / handle / export_table
from contract import Event, Reply  # noqa: E402

TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
MEDIA = pathlib.Path(tempfile.mkdtemp(prefix="orderbot_media_"))   # 下載的語音、照片放這裡
states = {}                     # 每個群組一份 state：{groupId: state}
lock = threading.Lock()         # 一次只處理一則訊息：簡單、不會搶 state
names = {}                      # userId → 顯示名稱（查過就記住）


# ── LINE port：所有和 LINE 說話的地方都在這四個函式 ──────────────────────────
TIMEOUT = 8        # 單次對 LINE 的呼叫上限秒數（整個 webhook 要在 10 秒內回完）


def call_line(url, body=None, headers=None, raw=False):
    """對 LINE 送 HTTP 請求（帶 Authorization: Bearer）。有 body 用 POST(JSON)，否則 GET。
    raw=True 回傳 bytes（下載檔案），否則回傳解析後的 JSON（空回應回 {}）。
    失敗會丟例外；錯誤訊息只含狀態碼與網址路徑，不含 token。"""
    h = {"Authorization": f"Bearer {TOKEN}", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        content = resp.read()
    if raw:
        return content
    return json.loads(content) if content.strip() else {}


def line_reply(reply_token, replies):
    """把 bot 的 Reply 送回群組。一次最多 5 則；X-Order-Bot-Kind 告訴 score.py 每則是什麼。
    送出失敗只記錄診斷（不含 token／訊息全文），不讓整個 webhook 失敗。"""
    replies = [r for r in replies if get(r, "text")][:5]
    if not reply_token or not replies:
        return False
    body = {"replyToken": reply_token,
            "messages": [{"type": "text", "text": str(get(r, "text"))[:5000]} for r in replies]}
    kinds = ",".join(str(get(r, "kind") or "other") for r in replies)
    try:
        call_line(f"{API}/v2/bot/message/reply", body, {"X-Order-Bot-Kind": kinds})
        return True
    except Exception as ex:
        print(f"✗ 回覆 LINE 失敗（{len(replies)} 則）：{type(ex).__name__} {getattr(ex, 'code', '')}")
        return False


def line_name(source):
    """查這個人在群組裡的顯示名稱；查不到就用 userId。"""
    uid = source.get("userId")
    if not uid:
        return "unknown"
    if uid in names:
        return names[uid]
    if source.get("groupId"):
        url = f"{API}/v2/bot/group/{source['groupId']}/member/{uid}"
    elif source.get("roomId"):
        url = f"{API}/v2/bot/room/{source['roomId']}/member/{uid}"
    else:
        url = f"{API}/v2/bot/profile/{uid}"
    try:
        names[uid] = call_line(url).get("displayName") or uid
    except Exception as ex:
        print(f"✗ 查顯示名稱失敗：{type(ex).__name__} {getattr(ex, 'code', '')}，改用 userId")
        return uid                      # 不記住失敗結果，下次再試
    return names[uid]


def line_content(message_id, suffix):
    """下載語音或照片，回傳檔案路徑（Event.file）。"""
    data = call_line(f"{DATA}/v2/bot/message/{message_id}/content", raw=True)
    path = MEDIA / f"{message_id}{suffix}"
    path.write_bytes(data)
    return str(path)


def to_row(x):
    """把 bot.export_table() 的一列轉成 dict，給 /table 回傳（欄位照 contract/types.py 的 OrderLine）。"""
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return dataclasses.asdict(x)
    return {f: get(x, f) for f in ("person", "item_id", "size", "sugar", "ice",
                                    "qty", "price", "toppings", "status")}

# ── 轉換：LINE 的格式 ⇄ 契約的格式 ─────────────────────────────────────────
def get(obj, name):
    """Reply／OrderLine 可以是 dataclass，也可以是 dict。"""
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


SUFFIX = {"audio": ".m4a", "image": ".jpg"}


def to_event(e):
    """把 LINE 的訊息事件轉成契約的 Event。"""
    msg = e["message"]
    typ = msg["type"]
    ts = datetime.datetime.fromtimestamp(e.get("timestamp", 0) / 1000, TAIPEI).strftime("%H:%M:%S")
    ev = Event(id=e.get("webhookEventId") or msg["id"], ts=ts, user=line_name(e["source"]), type=typ)
    if typ == "text":
        ev.text = msg.get("text", "")
    elif typ in SUFFIX:
        ev.file = line_content(msg["id"], SUFFIX[typ])
    return ev

# ── HTTP 伺服器：三個網址（contract/webhook.md §2）──────────────────────────
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/health":
            return self.send_json(200, {"ok": True, "contract": "1.0"})
        if u.path == "/table":                  # 這個群組目前的表：bot.export_table()
            g = urllib.parse.parse_qs(u.query).get("group", [""])[0]
            with lock:
                st = states.get(g)
                rows = [to_row(x) for x in bot.export_table(st)] if st is not None else []
            return self.send_json(200, rows)
        self.send_json(404, {"message": "not found"})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if urllib.parse.urlparse(self.path).path != PATH:
            return self.send_json(404, {"message": "not found"})
        # 1. 驗簽章：對「原始的 body bytes」算，不對就拒絕（任何人都能對公開網址亂送）
        sig = base64.b64encode(hmac.new(SECRET.encode(), raw, hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(sig, self.headers.get("X-Line-Signature", "")):
            print("✗ 簽章不對，拒絕（LINE_CHANNEL_SECRET 對嗎？）")
            return self.send_json(400, {"message": "bad signature"})
        for e in json.loads(raw).get("events", []):
            if e.get("type") != "message" or e["message"]["type"] not in ("text", "audio", "image", "sticker"):
                continue                        # 加入群組、已讀…這些不是訊息，略過
            src = e["source"]
            group = src.get("groupId") or src.get("roomId") or src.get("userId")
            try:
                ev = to_event(e)                                     # 2. LINE → Event
                with lock:                                           # 3. 呼叫你們的核心
                    st = states[group] if group in states else bot.new_state()
                    duplicate = ev.id in st.seen_event_ids
                    states[group], replies = bot.handle(ev, st)
                # Connector smoke checks must exercise the LINE reply path even
                # while the default fake NLU intentionally returns no operation.
                if args.test and ev.type == "text" and not duplicate and not replies:
                    replies = [Reply(
                        to_event=ev.id,
                        user=ev.user,
                        text=f"收到：{ev.text or ''}",
                        kind="other",
                    )]
                # 診斷只記類型與長度，不記訊息全文（個資）
                print(f"[{ev.ts}] {ev.type} id={ev.id[:8]} len={len(ev.text or '')} → {len(replies or [])} 則回覆"
                      f"（{','.join(str(get(r, 'kind')) for r in replies or [])}）")
                line_reply(e.get("replyToken"), list(replies or []))  # 4. Reply → LINE
            except Exception:
                print("✗ 處理這則訊息時出錯（下面是錯誤訊息；多半在 bot.py）：")
                traceback.print_exc()
        self.send_json(200, {})                 # 5. 回覆送出之後才回 200


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    mode = "測試模式：回覆送到模擬 LINE " + API if args.test else "接真的 LINE：" + API
    print(f"團購機器人開著：http://localhost:{PORT}{PATH}（{mode}）")
    print("Ctrl+C 結束。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
