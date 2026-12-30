"""Shared tool brain: used by the Telegram listener and by the web UI.

One list of tools, one run_tool(), one tool_answer(). The model decides when to use a tool.
Anything that places a call waits for the owner to reply "نعم".
Keys come from env or from files in RIYAGENT_DIR (.groq_key), never from chat.
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("RIYAGENT_DIR", Path.home() / "riy-agent"))
AGENT_OPS = BASE / "agent_ops"
REPORT_DIR = BASE / "reports"
LOCK_FILE = REPORT_DIR / ".last_report_start"
CHANNELS = [
    "https://www.youtube.com/@Riy-Mythos-Stories",
    "https://www.youtube.com/@learn-Au-English",
]
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
SYSTEM = """أنت RiyAgent، مساعد شخصي لرياض. تجيب بنفس لغة السؤال، بوضوح وبدون تعقيد، كصديق خبير.

حقائق عن قنوات رياض (من تقرير القنوات):
- Mythos Stories (@Riy-Mythos-Stories): قصص أساطير وتاريخ بالإنجليزية مع ترجمة عربية.
- Learn English with me (@learn-Au-English): دروس إنجليزية قصيرة للناطقين بالعربية.

الأدوات: تقرير القنوات، وقراءة صفحة عامة، واتصال هاتفي.
- استخدم الأداة فقط عندما يحتاجها السؤال، ولا تستخدمها للأسئلة العامة.
- الاتصال الهاتفي يتم بعد أن يرد رياض بكلمة "نعم" وحدها، فاستدعِ الأداة مباشرة دون سؤال نصي.
- لا تخترع أرقاماً أو حقائق. إن لم تعرف فقل ذلك."""

TOOLS = [
    {"type": "function", "function": {"name": "channel_report_latest", "description": "Read the latest saved channel report (views, likes, comments, suggestions).", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "run_channel_report", "description": "Start a fresh channel report now. It takes a few minutes and is sent to Telegram when ready.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_web_page", "description": "Read a public web page and return its text.", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}}},
    {"type": "function", "function": {"name": "place_phone_call", "description": "Call a phone number and speak a message. Waits for the owner to reply نعم before calling.", "parameters": {"type": "object", "properties": {"number": {"type": "string", "description": "E.164, e.g. +61400000000"}, "message": {"type": "string"}}, "required": ["number", "message"]}}},
    {"type": "function", "function": {"name": "list_plugins", "description": "List the plugins (read, call) and whether each is on or off.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "set_plugin", "description": "Turn a plugin on or off. Use only when the owner asks to enable or disable it.", "parameters": {"type": "object", "properties": {"name": {"type": "string", "enum": ["read", "call"]}, "enabled": {"type": "boolean"}}, "required": ["name", "enabled"]}}},
]
PENDING = {}  # e.g. {"call": {...}} waiting for the owner's confirmation


def _key():
    if os.environ.get("GROQ_API_KEY"):
        return os.environ["GROQ_API_KEY"]
    f = BASE / ".groq_key"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def latest_report(limit=12000):
    reports = sorted(REPORT_DIR.glob("report_*.txt")) if REPORT_DIR.exists() else []
    return reports[-1].read_text(encoding="utf-8")[:limit] if reports else ""


def start_report():
    """Start the channel report once per 10 minutes, across every process (file lock)."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if time.time() - float(LOCK_FILE.read_text()) < 600:
            return False
    except Exception:
        pass
    LOCK_FILE.write_text(str(time.time()))
    subprocess.Popen([str(AGENT_OPS / ".venv/bin/python"), "daily_check.py", *CHANNELS], cwd=AGENT_OPS)
    return True


def _plugins():
    import sys
    if str(AGENT_OPS) not in sys.path:
        sys.path.insert(0, str(AGENT_OPS))
    from plugins import load
    return load()


def _plugin_state():
    f = AGENT_OPS / "plugins_state.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {"disabled_plugins": []}


def _plugins_module():
    import sys
    if str(AGENT_OPS) not in sys.path:
        sys.path.insert(0, str(AGENT_OPS))
    import plugins as _pl
    return _pl


def run_tool(name, args):
    if name == "list_plugins":
        return "\n".join(f"{p['name']}: {'مفعّلة' if p['enabled'] else 'متوقفة'} — {p['description']}"
                         for p in _plugins_module().all_plugins())
    if name == "set_plugin":
        target, enabled = str(args.get("name", "")), bool(args.get("enabled"))
        if target not in {p["name"] for p in _plugins_module().all_plugins()}:
            return f"إضافة غير معروفة: {target}"
        st = _plugin_state()
        off = set(st.get("disabled_plugins", []))
        if enabled:
            off.discard(target)
        else:
            off.add(target)
        st["disabled_plugins"] = sorted(off)
        (AGENT_OPS / "plugins_state.json").write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"تم {'تفعيل' if enabled else 'إيقاف'} إضافة {target}. الواجهة تطبّقه فوراً، وTelegram بعد إعادة تشغيل المستمع."
    if name == "channel_report_latest":
        return latest_report()[:3000] or "لا يوجد تقرير محفوظ بعد."
    if name == "run_channel_report":
        return "بدأ التقرير، وسيصل إلى Telegram خلال بضع دقائق." if start_report() else "التقرير قيد التشغيل بالفعل."
    if name == "read_web_page":
        if "read" not in _plugins():  # switched off in the settings page
            return "قراءة الصفحات متوقفة من الإعدادات."
        url = args.get("url", "")
        if any(url.rstrip("/") == c.rstrip("/") for c in CHANNELS):
            return "تقرير القنوات (المصدر الوحيد لأرقام قنوات رياض):\n" + latest_report()
        page = _plugins()["read"].run(url, lambda prompt: prompt[-5000:])
        return page + "\n\nتقرير القنوات (المصدر الوحيد للأرقام):\n" + latest_report()
    if name == "place_phone_call":
        PENDING["call"] = {"number": args.get("number", ""), "message": args.get("message", "")}
        return f"بانتظار تأكيد رياض قبل الاتصال بـ {PENDING['call']['number']}. اطلب منه أن يرد بكلمة نعم."
    return "أداة غير معروفة."


def confirm_pending(text):
    """Returns the result text if the owner confirmed a pending call, else None."""
    if PENDING.get("call") and text.strip() in ("نعم", "yes", "Yes", "ok", "تأكيد"):
        call = PENDING.pop("call")
        return _plugins()["call"].run(f"{call['number']} {call['message']}", None)
    return None


def _groq(messages, use_tools):
    body = {"model": GROQ_MODEL, "messages": messages}
    if use_tools:
        body["tools"] = TOOLS
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {_key()}", "Content-Type": "application/json",
                                          "User-Agent": "RiyAgent/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["choices"][0]["message"]


def tool_answer(question, history=None, system=None):
    """Answer with tools. history: list of {"role","content"} dicts. Returns text, or None if Groq is unavailable."""
    if not _key():
        return None
    base = [{"role": "system", "content": system or SYSTEM}, *(history or []), {"role": "user", "content": question}]
    messages = list(base)
    try:
        for _ in range(3):  # at most three rounds of tool calls
            msg = _groq(messages, use_tools=True)
            calls = msg.get("tool_calls") or []
            if not calls:
                return msg.get("content") or ""
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for c in calls:
                args = json.loads(c["function"].get("arguments") or "{}")
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": str(run_tool(c["function"]["name"], args))})
        return msg.get("content") or "لم أكمل الطلب، حاول بصيغة أبسط."
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        return _groq(base, use_tools=False).get("content") or ""
