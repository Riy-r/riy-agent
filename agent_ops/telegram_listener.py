"""Telegram chat with RiyAgent (stdlib only, runs as riyagent-telegram.service).

Accepts messages only from TELEGRAM_CHAT_ID. Commands:
  /report  run the channel report now
  /status  show the timer and the last report file
  anything else goes to an LLM (Groq first, Gemini as fallback).

Keys are read from env, or from the existing files in RIYAGENT_DIR (.groq_key, .gemini_key),
so they never appear in chat.
"""
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
BASE = Path(os.environ.get("RIYAGENT_DIR", Path.home() / "riy-agent"))
AGENT_OPS = BASE / "agent_ops"
REPORT_DIR = BASE / "reports"
CHANNELS = [
    "https://www.youtube.com/@Riy-Mythos-Stories",
    "https://www.youtube.com/@learn-Au-English",
]
GROQ_MODEL = os.environ.get("GROQ_MODEL", "allam-2-7b")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
SYSTEM = ("أنت RiyAgent، مساعد شخصي يتحدث العربية بوضوح. تساعد رياض في قناتيه على يوتيوب "
          "وفي مشاريعه. لا تنفّذ نشراً أو دفعاً أو تغييراً في الحسابات، بل تقترح وتنتظر موافقته.")


def _key(name, env):
    if os.environ.get(env):
        return os.environ[env]
    f = BASE / name
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


GROQ_KEY = _key(".groq_key", "GROQ_API_KEY")
GEMINI_KEY = _key(".gemini_key", "GEMINI_API_KEY")


def tg(method, **params):
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=60) as r:
        return json.loads(r.read())


def send(text):
    for start in range(0, len(text), 3900):
        tg("sendMessage", chat_id=CHAT_ID, text=text[start:start + 3900])


def ask_groq(question):
    body = json.dumps({"model": GROQ_MODEL, "messages": [
        {"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]}).encode()
    # Groq sits behind Cloudflare, which rejects the default Python user agent with 403.
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=body,
                                 headers={"Authorization": f"Bearer {GROQ_KEY}",
                                          "Content-Type": "application/json",
                                          "User-Agent": "RiyAgent/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def ask_gemini(question):
    body = json.dumps({"systemInstruction": {"parts": [{"text": SYSTEM}]},
                       "contents": [{"parts": [{"text": question}]}]}).encode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]


def answer(question):
    errors = []
    for name, fn, key in (("Groq", ask_groq, GROQ_KEY), ("Gemini", ask_gemini, GEMINI_KEY)):
        if not key:
            continue
        try:
            return fn(question)
        except Exception as e:  # fall through to the next provider
            errors.append(f"{name}: {e}")
    return "تعذّر الرد الآن.\n" + "\n".join(errors) if errors else "لا توجد مفاتيح ذكاء اصطناعي مضبوطة."


def run_report():
    send("⏳ أعد التقرير الآن، لحظات...")
    subprocess.Popen([str(AGENT_OPS / ".venv/bin/python"), "daily_check.py", *CHANNELS], cwd=AGENT_OPS)


def status():
    reports = sorted(REPORT_DIR.glob("report_*.txt")) if REPORT_DIR.exists() else []
    last = reports[-1].name if reports else "لا يوجد تقرير بعد"
    timer = subprocess.run(["systemctl", "--user", "list-timers", "riyagent-daily.timer", "--no-pager"],
                           capture_output=True, text=True).stdout.strip().splitlines()
    nxt = timer[1][:80] if len(timer) > 1 else "غير معروف"
    return f"🟢 البوت يعمل\n⏰ التقرير التالي: {nxt}\n📄 آخر تقرير: {last}"


PLUGINS = None


def handle(text):
    global PLUGINS
    text = text.strip()
    if PLUGINS is None:
        import sys
        sys.path.insert(0, str(AGENT_OPS))
        from plugins import load
        PLUGINS = load()
    if text.lower() in ("help", "/help", "مساعدة"):
        text = "/help"
    cmd = text.split()[0].lstrip("/").split("@")[0] if text.startswith("/") else ""
    if cmd in PLUGINS:
        arg = text[len(cmd) + 1:].strip() if text.startswith("/") else ""
        send(PLUGINS[cmd].run(arg, answer))
    elif cmd == "help":
        lines = ["الأوامر المتاحة:", "/report — تقرير القنوات", "/status — حالة البوت"]
        lines += [f"/{m.COMMAND} — {m.DESCRIPTION}" for m in PLUGINS.values()]
        send("\n".join(lines))
    elif text.startswith("/report"):
        run_report()
    elif text.startswith("/status"):
        send(status())
    elif text.startswith("/start"):
        send("مرحباً رياض. أرسل /report لتقرير القنوات، أو /status للحالة، أو اكتب أي سؤال.")
    else:
        send(answer(text))


def main():
    offset = None
    while True:
        try:
            params = {"timeout": 25, "allowed_updates": json.dumps(["message"])}
            if offset:
                params["offset"] = offset
            for u in tg("getUpdates", **{k: v for k, v in params.items()}).get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                # Only the owner's chat may talk to the agent.
                if str(msg.get("chat", {}).get("id")) != str(CHAT_ID) or "text" not in msg:
                    continue
                handle(msg["text"])
        except Exception as e:
            time.sleep(10)  # network hiccup: back off and keep listening
            print(f"listener error: {e}", flush=True)


if __name__ == "__main__":
    main()
