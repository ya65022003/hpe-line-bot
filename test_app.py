"""離線測試：搜尋、簽章、webhook（mock LINE reply，不真的呼叫 LINE）。"""
import base64
import hashlib
import hmac
import json
import os

os.environ["LINE_CHANNEL_SECRET"] = "test-secret"
os.environ["LINE_CHANNEL_ACCESS_TOKEN"] = "test-token"

import app as bot

sent = []
bot.reply_text = lambda token, text: sent.append((token, text))
client = bot.app.test_client()


def sign(body: bytes) -> str:
    return base64.b64encode(
        hmac.new(b"test-secret", body, hashlib.sha256).digest()
    ).decode()


def post_event(event):
    body = json.dumps({"events": [event]}).encode()
    return client.post(
        "/webhook", data=body,
        headers={"X-Line-Signature": sign(body), "Content-Type": "application/json"},
    )


# health
r = client.get("/")
assert r.status_code == 200 and r.get_json()["entries"] == 17, r.get_json()

# 搜尋命中
cases = [
    ("X10000 最多可以擴到多大？", "x10000-scale"),
    ("S6V65A 是什麼", "din-sku"),
    ("Context Graph 現在可以用嗎", "context-graph"),
    ("Synology NFS 怎麼搬", "x10000-nfs-migration"),
]
for q, expected in cases:
    e = bot.search(q)
    assert e and e["id"] == expected, (q, e)

# 查不到不硬猜
assert bot.search("今天天氣如何") is None
assert bot.search("X20000 最大容量多少") is None or bot.search("X20000 最大容量多少")["id"] != "x10000-scale"

# 其他產品不能誤命中 X10000 答案（同事最容易這樣問）
for q in [
    "B10000 最大容量多少",
    "Alletra 9000 支援什麼協定",
    "StoreOnce 備份怎麼做",
    "Primera 價格多少",
    "X10000 跟 Dell PowerScale 差在哪",
]:
    assert bot.search(q) is None, (q, bot.search(q))

# 但 B10000 定位差別、DIN 的 RTX PRO 6000 仍要答得出來
assert bot.search("X10000 和 B10000 差在哪")["id"] == "x10000-vs-b10000"
assert bot.search("DIN RTX PRO 6000 最多幾台")["id"] == "din-sku"

# webhook: follow 歡迎訊息
sent.clear()
r = post_event({"type": "follow", "replyToken": "t1"})
assert r.status_code == 200 and sent and "HPE Storage" in sent[0][1]

# webhook: 文字問題
sent.clear()
r = post_event({"type": "message", "replyToken": "t2",
                "message": {"type": "text", "text": "X10000 支援哪些協定？"}})
assert r.status_code == 200 and "NFSv4.1" in sent[0][1] and "來源" in sent[0][1]

# webhook: 幫助
sent.clear()
r = post_event({"type": "message", "replyToken": "t3",
                "message": {"type": "text", "text": "幫助"}})
assert r.status_code == 200 and "可以問的主題" in sent[0][1]

# 簽章錯誤要擋
r = client.post("/webhook", data=b'{"events":[]}',
                headers={"X-Line-Signature": "bad", "Content-Type": "application/json"})
assert r.status_code == 400

print("ALL TESTS PASSED")
