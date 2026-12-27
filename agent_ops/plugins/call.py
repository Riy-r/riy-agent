"""/call +E164 text — place an outbound phone call via Twilio that speaks the text.

Env (set in agent_ops/.env on the server, never in chat):
  TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM (your Twilio number, E.164)
Trial accounts can only call numbers verified in the Twilio console.
Outbound only. Incoming calls need a public HTTPS webhook (not built yet).
"""
import base64
import os
import re
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

COMMAND = "call"
DESCRIPTION = "يتصل برقم ويقرأ النص. مثال: /call +61400000000 مرحباً من RiyAgent"
PHONE = re.compile(r"^\+\d{8,15}$")
MAX_TEXT = 300


def run(arg, summarize):
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    sender = os.environ.get("TWILIO_FROM", "")
    if not (sid and token and sender):
        return ("📞 الاتصال غير مضبوط بعد. يلزم إضافة TWILIO_ACCOUNT_SID و TWILIO_AUTH_TOKEN "
                "و TWILIO_FROM إلى agent_ops/.env على السيرفر.")
    parts = (arg or "").split(maxsplit=1)
    if len(parts) < 2 or not PHONE.match(parts[0]):
        return "⚠️ الصيغة: /call +61400000000 النص الذي تريد أن يُقال"
    to, text = parts[0], parts[1][:MAX_TEXT]
    lang = "arb" if re.search(r"[\u0600-\u06FF]", text) else "en-AU"
    voice = ' voice="Polly.Zeina"' if lang == "arb" else ""
    twiml = f'<Response><Say language="{lang}"{voice}>{escape(text)}</Say></Response>'
    data = urllib.parse.urlencode({"To": to, "From": sender, "Twiml": twiml}).encode()
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json", data=data,
        headers={"Authorization": "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode(),
                 "User-Agent": "RiyAgent/1.0"})
    try:
        import json
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
        return f"📞 بدأت المكالمة إلى {to} (الحالة: {body.get('status', 'unknown')})."
    except urllib.error.HTTPError as e:
        return f"⚠️ رفض Twilio الاتصال ({e.code}). تحقق من الرقم وأنه مُفعّل في حساب التجربة."
    except Exception as e:
        return f"⚠️ تعذّر الاتصال: {e}"
