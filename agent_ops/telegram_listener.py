"""Telegram chat with RiyAgent (stdlib only, runs as riyagent-telegram.service).

Only the owner's chat (TELEGRAM_CHAT_ID) is answered. Commands: /report /status /read /call /help.
Free text goes to the LLM. Groq models that support tools can call the tools below;
anything that places a call waits for the owner to reply "نعم".
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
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
SYSTEM = """أنت RiyAgent، مساعد شخصي لرياض. تجيب بنفس لغة السؤال.

حقائق عن قنوات رياض (من تقرير القنوات):
- Mythos Stories (@Riy-Mythos-Stories): قصص أساطير وتاريخ بالإنجليزية مع ترجمة عربية.
- Learn English with me (@learn-Au-English): دروس إنجليزية قصيرة للناطقين بالعربية.

الأدوات المتاحة لك: تقرير القنوات، وحالة البوت، وقراءة صفحة عامة، واتصال هاتفي.
- استخدم الأداة عندما يحتاجها السؤال فعلاً، ولا تستخدمها للأسئلة العامة.
- عند طلب اتصال، استدعِ أداة place_phone_call مباشرة دون أن تسأل عن التأكيد نصياً. التنفيذ الفعلي يتم بعد أن يرد رياض بكلمة "نعم" وحدها.
- لا تخترع أرقاماً أو حقائق. إن لم تعرف فقل ذلك."""
TOOLS = [
    {"type": "function", "function": {"name": "channel_report_latest", "description": "Read the latest saved channel report (views, likes, comments, suggestions).", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "run_channel_report", "description": "Start a fresh channel report now. It takes a few minutes and is sent to Telegram when ready.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_web_page", "description": "Read a public web page and return its text.", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}}},
    {"type": "function", "function": {"name": "place_phone_call", "description": "Call a phone number and speak a message. Waits for the owner to reply نعم before calling.", "parameters": {"type": "object", "properties": {"number": {"type": "string", "description": "E.164, e.g. +61400000000"}, "message": {"type": "string"}}, "required": ["number", "message"]}}},
]
PENDING = {}  # e.g. {"call": {...}} waiting for the owner's confirmation
HISTORY = []  # recent turns, so follow-up questions make sense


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


def remember(role, text):
    HISTORY.append({"role": role, "content": text})
    del HISTORY[:-8]


def _groq(messages, use_tools):
    body = {"model": GROQ_MODEL, "messages": messages}
    if use_tools:
        body["tools"] = TOOLS
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {GROQ_KEY}",
                                          "Content-Type": "application/json",
                                          "User-Agent": "RiyAgent/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["choices"][0]["message"]


def ask_groq(question):
    messages = [{"role": "system", "content": SYSTEM}, *HISTORY, {"role": "user", "content": question}]
    try:
        for _ in range(3):  # at most three rounds of tool calls
            msg = _groq(messages, use_tools=True)
            calls = msg.get("tool_calls") or []
            if not calls:
                return msg.get("content") or ""
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for c in calls:
                args = json.loads(c["function"].get("arguments") or "{}")
                result = run_tool(c["function"]["name"], args)
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": str(result)})
        return msg.get("content") or "لم أكمل الطلب، حاول بصيغة أبسط."
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        # The model does not support tools: answer without them.
        return _groq([{"role": "system", "content": SYSTEM}, *HISTORY, {"role": "user", "content": question}],
                     use_tools=False).get("content") or ""


def ask_gemini(question):
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                for m in HISTORY] + [{"role": "user", "parts": [{"text": question}]}]
    body = json.dumps({"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}).encode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]


def latest_report(limit=12000):
    reports = sorted(REPORT_DIR.glob("report_*.txt")) if REPORT_DIR.exists() else []
    return reports[-1].read_text(encoding="utf-8")[:limit] if reports else ""


def summarize_page(prompt):
    """Summaries use numbers from the latest report, never numbers from page text."""
    rule = ("\n\nقاعدة: الأرقام (المشتركون، المشاهدات، الإعجابات، التعليقات) خذها فقط من تقرير القنوات التالي. "
            "إن لم يرد الرقم في التقرير فقل إنه غير متوفر، ولا تخترع أرقاماً.\n\nتقرير القنوات:\n")
    return ask_groq(prompt + rule + latest_report()) if GROQ_KEY else ask_gemini(prompt + rule + latest_report())


def run_tool(name, args):
    if name == "channel_report_latest":
        reports = sorted(REPORT_DIR.glob("report_*.txt")) if REPORT_DIR.exists() else []
        return reports[-1].read_text(encoding="utf-8")[:3000] if reports else "لا يوجد تقرير محفوظ بعد."
    if name == "run_channel_report":
        if run_report():
            return "بدأ التقرير، وسيصل إلى Telegram خلال بضع دقائق."
        return "التقرير قيد التشغيل بالفعل، لن أبدأ نسخة أخرى."
    if name == "read_web_page":
        from plugins import load
        url = args.get("url", "")
        if any(url.rstrip("/") == c.rstrip("/") for c in CHANNELS):
            # Our own channels: the saved report is the only source, never the page text.
            return "تقرير القنوات (المصدر الوحيد لأرقام قنوات رياض):\n" + latest_report()
        page = load()["read"].run(url, lambda prompt: prompt[-5000:])
        return page + "\n\nتقرير القنوات (المصدر الوحيد للأرقام):\n" + latest_report()
    if name == "place_phone_call":
        PENDING["call"] = {"number": args.get("number", ""), "message": args.get("message", "")}
        return (f"بانتظار تأكيد رياض قبل الاتصال بـ {PENDING['call']['number']}. "
                "اطلب منه أن يرد بكلمة نعم.")
    return "أداة غير معروفة."


def answer(question):
    if PENDING.get("call") and question.strip() in ("نعم", "yes", "Yes", "ok", "تأكيد"):
        call = PENDING.pop("call")
        from plugins import load
        return load()["call"].run(f"{call['number']} {call['message']}", None)
    remember("user", question)
    reply = ""
    errors = []
    if GROQ_KEY:
        try:
            reply = ask_groq(question)
        except Exception as e:
            errors.append(f"Groq: {e}")
    if not reply and GEMINI_KEY:
        try:
            reply = ask_gemini(question)
        except Exception as e:
            errors.append(f"Gemini: {e}")
    if not reply:
        reply = "تعذّر الرد الآن.\n" + "\n".join(errors) if errors else "لا توجد مفاتيح ذكاء اصطناعي مضبوطة."
    remember("assistant", reply)
    return reply


LAST_REPORT_START = 0.0


def run_report():
    """Start the channel report, but never twice within 10 minutes (a repeated tool call would send it twice)."""
    global LAST_REPORT_START
    if time.time() - LAST_REPORT_START < 600:
        return False
    LAST_REPORT_START = time.time()
    send("⏳ أعد التقرير الآن، لحظات...")
    subprocess.Popen([str(AGENT_OPS / ".venv/bin/python"), "daily_check.py", *CHANNELS], cwd=AGENT_OPS)
    return True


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
        sys.path.insert(0, str(AGENT_OPS))
        from plugins import load
        PLUGINS = load()
    if text.lower() in ("help", "/help", "مساعدة"):
        text = "/help"
    cmd = text.split()[0].lstrip("/").split("@")[0] if text.startswith("/") else ""
    if cmd in PLUGINS:
        arg = text[len(cmd) + 1:].strip()
        send(PLUGINS[cmd].run(arg, summarize_page))
    elif cmd == "help":
        lines = ["الأوامر المتاحة:", "/report — تقرير القنوات", "/status — حالة البوت"]
        lines += [f"/{m.COMMAND} — {m.DESCRIPTION}" for m in PLUGINS.values()]
        lines.append("أو اكتب سؤالك عادياً، وسأستخدم الأدوات عند الحاجة.")
        send("\n".join(lines))
    elif cmd == "report":
        run_report()
    elif cmd == "status":
        send(status())
    else:
        send(answer(text))


def main():
    offset = None
    while True:
        try:
            params = {"timeout": 25, "allowed_updates": json.dumps(["message"])}
            if offset:
                params["offset"] = offset
            for u in tg("getUpdates", **params).get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                if str(msg.get("chat", {}).get("id")) != str(CHAT_ID) or "text" not in msg:
                    continue  # only the owner's chat
                handle(msg["text"])
        except Exception as e:
            print(f"listener error: {e}", flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
