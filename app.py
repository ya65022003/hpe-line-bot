"""
HPE Storage 規格查詢 LINE Bot
範圍：HPE Alletra Storage MP X10000 + Data Intelligence Node（知識庫可擴充）
原則：只回答 knowledge_base.json 裡的內容，每則附來源；
      查不到就說查不到，不硬猜；報價、相容性以 HPE 報價 / SPOCK 為準。

環境變數（放在 Railway Variables，不要寫進程式或 Git）：
  LINE_CHANNEL_SECRET        LINE Developers Console 的 Channel secret
  LINE_CHANNEL_ACCESS_TOKEN  Messaging API 的 Channel access token
  PORT                       Railway 自動提供
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
from pathlib import Path

import requests
from flask import Flask, abort, request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

BASE = Path(__file__).parent
KB = json.loads((BASE / "knowledge_base.json").read_text(encoding="utf-8"))
ENTRIES = KB["entries"]
FALLBACK = KB["fallback"]

CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "").strip()
CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
REPLY_URL = "https://api.line.me/v2/bot/message/reply"
PROFILE_URL = "https://api.line.me/v2/bot/profile/{}"
_profile_cache = {}

app = Flask(__name__)

WELCOME = (
    "你好，我是 HPE Storage 規格查詢小幫手。\n\n"
    "目前可查 HPE Alletra Storage MP X10000 + Data Intelligence Node，"
    "答案來自 HPE 官方文件（QuickSpecs），每則都附來源。\n\n"
    "可以直接問，例如：\n"
    "• X10000 最多可以擴到多大？\n"
    "• X10000 支援哪些協定？\n"
    "• Data Intelligence Node 是什麼？\n"
    "• Synology NFS 怎麼搬到 X10000？\n\n"
    "查不到我會直接說查不到，不會硬猜。輸入「幫助」看完整主題。"
)


# 知識庫目前只有 X10000 + DIN。問到其他產品時，即使問法帶著
# 「最大容量」「協定」「價格」等通用關鍵字，也不能拿 X10000 的
# 答案來回，否則同事會拿到別的產品的規格。寧可回查不到。
OUT_OF_SCOPE_TERMS = (
    "alletra 9000", "alletra 6000", "alletra 5000", "alletra 4000",
    "primera", "nimble", "3par", "storeonce", "msa", "xp8", "xp7",
    "simplivity", "powerscale", "powerstore", "isilon", "netapp",
    "ontap", "pure storage", "flashblade", "vast data", "weka",
)


def search(query: str):
    """關鍵字比對：命中關鍵字最多的條目勝出；0 命中就回 fallback。"""
    q = query.strip().lower()
    if not q:
        return None
    compact = q.replace(" ", "")
    # 不存在的產品型號不要被通用關鍵字（最大容量等）誤命中
    if "x20000" in compact:
        return None
    # 其他 HPE storage / 競品不在知識庫範圍內，不硬套 X10000 答案
    if any(term.replace(" ", "") in compact for term in OUT_OF_SCOPE_TERMS):
        return None
    # B10000 只回答與 X10000 的定位差別；問 B10000 本身的規格
    # （容量、價格、協定細節）知識庫沒有，回查不到。
    if "b10000" in compact and not any(
        word in q for word in ("差", "比較", "vs", "是什麼", "定位", "區塊", "block")
    ):
        return None
    best, best_score = None, 0
    for entry in ENTRIES:
        score = 0
        haystack = " ".join(
            [entry["question"], entry["answer"]] + entry["keywords"]
        ).lower()
        for kw in entry["keywords"]:
            if kw.lower() in q:
                score += 3 + min(len(kw) // 4, 6)
        for word in q.split():
            if len(word) >= 2 and word in haystack:
                score += 1
        if score > best_score:
            best, best_score = entry, score
    return best if best_score >= 3 else None


# ---------- docs/ 文件搜尋（免費版：丟文件進來自己讀） ----------
# 支援 PDF / Word / txt / md。啟動時讀取、切段，查詢時用
# 中文雙字詞 + 英文單字做關鍵字比對，回最相關段落並標出處。
# 只回文件原文，不生成、不亂編；搜不到就回查不到。

DOCS_DIR = BASE / "docs"


def _read_doc(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix in (".txt", ".md"):
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
        if suffix == ".docx":
            import docx
            return "\n".join(par.text for par in docx.Document(str(path)).paragraphs)
    except Exception as exc:
        log.warning("讀取文件失敗 %s: %s", path.name, exc)
    return ""


def _chunks(text: str, size: int = 600):
    paras = [t.strip() for t in re.split(r"\n\s*\n", text) if t.strip()]
    buf = ""
    for para in paras:
        if len(buf) + len(para) + 1 <= size:
            buf = (buf + "\n" + para).strip()
        else:
            if buf:
                yield buf
            while len(para) > size:
                yield para[:size]
                para = para[size - 100:]
            buf = para
    if buf:
        yield buf


def _tokens(text: str):
    text = text.lower()
    toks = re.findall(r"[a-z0-9][a-z0-9._%+-]*", text)
    han = re.findall(r"[\u4e00-\u9fff]+", text)
    for run in han:
        toks += [run[i:i + 2] for i in range(len(run) - 1)] or [run]
    return toks


def _load_docs():
    chunks = []
    if DOCS_DIR.is_dir():
        for path in sorted(DOCS_DIR.iterdir()):
            if path.name.lower() == "readme.md" or path.suffix.lower() not in (".txt", ".md", ".pdf", ".docx"):
                continue
            for chunk in _chunks(_read_doc(path)):
                chunks.append({"file": path.name, "text": chunk,
                               "tokens": set(_tokens(chunk))})
    log.info("docs 索引完成：%d 段", len(chunks))
    return chunks


DOC_CHUNKS = _load_docs()


def search_docs(query: str):
    """回 (檔案名, 段落) 或 None。門檻避免硬湊不相關段落。"""
    qtoks = set(_tokens(query))
    # 問句虛詞不算命中
    qtoks -= {"什麼", "多少", "可以", "怎麼", "如何", "有沒", "沒有", "是否", "請問", "一下"}
    if not qtoks or not DOC_CHUNKS:
        return None
    best, best_score = None, 0
    for chunk in DOC_CHUNKS:
        score = len(qtoks & chunk["tokens"])
        if score > best_score:
            best, best_score = chunk, score
    # 至少命中 2 個詞，且覆蓋查詢詞彙三成以上才回
    if best and best_score >= 2 and best_score >= len(qtoks) * 0.3:
        return best["file"], best["text"]
    return None


def format_answer(entry: dict) -> str:
    return (
        f"{entry['answer']}\n\n"
        f"📎 來源：{entry['source']}\n"
        f"⚠️ 報價與相容性請以 HPE 正式報價 / SPOCK 為準。"
    )


def help_text() -> str:
    lines = ["可以問的主題（直接打字問就好）：", ""]
    for e in ENTRIES:
        lines.append(f"• {e['question']}")
    lines.append("")
    lines.append("不在上面、或問到價格與相容性細節，我會說查不到，")
    lines.append("請以 HPE 正式報價 / SPOCK 為準。")
    return "\n".join(lines)


def display_name(user_id: str) -> str:
    """用 LINE Profile API 查顯示名稱，查不到就回 userId 前段。"""
    if not user_id:
        return "未知使用者"
    if user_id in _profile_cache:
        return _profile_cache[user_id]
    name = user_id[:8] + "…"
    if CHANNEL_ACCESS_TOKEN:
        try:
            resp = requests.get(
                PROFILE_URL.format(user_id),
                headers={"Authorization": f"Bearer {CHANNEL_ACCESS_TOKEN}"},
                timeout=5,
            )
            if resp.status_code == 200:
                name = resp.json().get("displayName") or name
        except requests.RequestException:
            pass
    _profile_cache[user_id] = name
    return name


def reply_text(reply_token: str, text: str) -> None:
    if not CHANNEL_ACCESS_TOKEN:
        log.error("LINE_CHANNEL_ACCESS_TOKEN 未設定，無法回覆")
        return
    # LINE 單則文字訊息上限 5000 字，保守截斷
    resp = requests.post(
        REPLY_URL,
        headers={
            "Authorization": f"Bearer {CHANNEL_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        },
        json={
            "replyToken": reply_token,
            "messages": [{"type": "text", "text": text[:4900]}],
        },
        timeout=10,
    )
    if resp.status_code != 200:
        log.error("LINE reply 失敗 %s: %s", resp.status_code, resp.text[:300])


def verify_signature(body: bytes, signature: str) -> bool:
    if not CHANNEL_SECRET or not signature:
        return False
    digest = hmac.new(CHANNEL_SECRET.encode(), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature)


@app.get("/")
def health():
    return {"status": "ok", "entries": len(ENTRIES), "doc_chunks": len(DOC_CHUNKS)}


@app.post("/webhook")
def webhook():
    body = request.get_data()
    signature = request.headers.get("X-Line-Signature", "")
    if not verify_signature(body, signature):
        log.warning("webhook 簽章驗證失敗")
        abort(400)

    payload = request.get_json(silent=True) or {}
    for event in payload.get("events", []):
        reply_token = event.get("replyToken")
        if not reply_token:
            continue
        etype = event.get("type")
        user_id = (event.get("source") or {}).get("userId", "")
        who = display_name(user_id)
        if etype == "follow":
            log.info("新好友：%s (%s)", who, user_id)
            reply_text(reply_token, WELCOME)
        elif etype == "message" and event.get("message", {}).get("type") == "text":
            text = (event["message"].get("text") or "").strip()
            if text.lower() in ("幫助", "help", "說明", "選單", "hi", "hello", "你好"):
                log.info("提問 [%s]：%s", who, text[:200])
                reply_text(reply_token, help_text() if text not in ("hi", "hello", "你好") else WELCOME)
                continue
            entry = search(text)
            if entry:
                log.info("提問 [%s] 命中 %s：%s", who, entry["id"], text[:200])
                reply_text(reply_token, format_answer(entry))
            else:
                doc = search_docs(text)
                if doc:
                    log.info("提問 [%s] 文件命中 %s：%s", who, doc[0], text[:200])
                    reply_text(reply_token,
                               f"{doc[1]}\n\n📎 來源文件：{doc[0]}\n"
                               "⚠️ 以上為文件原文段落，報價與相容性請以 HPE 正式報價 / SPOCK 為準。")
                else:
                    log.info("提問 [%s] 未命中：%s", who, text[:200])
                    reply_text(reply_token, FALLBACK)
    return "OK"


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
