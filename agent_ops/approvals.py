"""Telegram approval channel for RiyAgent (stdlib only).

Env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
request_approval() sends a message with Approve/Deny buttons and waits for a tap.
"""
import json
import os
import time
import urllib.parse
import urllib.request

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
API = f"https://api.telegram.org/bot{TOKEN}"


def _call(method, **params):
    data = urllib.parse.urlencode(
        {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()}
    ).encode()
    with urllib.request.urlopen(f"{API}/{method}", data=data, timeout=60) as r:
        return json.loads(r.read())


def notify(text: str):
    return _call("sendMessage", chat_id=CHAT_ID, text=text)


def request_approval(text: str, timeout_s: int = 1800) -> bool:
    """Returns True only if the user taps Approve before the timeout."""
    msg = _call(
        "sendMessage",
        chat_id=CHAT_ID,
        text=text,
        reply_markup={"inline_keyboard": [[
            {"text": "✅ موافقة", "callback_data": "approve"},
            {"text": "❌ رفض", "callback_data": "deny"},
        ]]},
    )
    msg_id = msg["result"]["message_id"]
    offset = None
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        params = {"timeout": 25, "allowed_updates": ["callback_query"]}
        if offset:
            params["offset"] = offset
        updates = _call("getUpdates", **params).get("result", [])
        for u in updates:
            offset = u["update_id"] + 1
            cq = u.get("callback_query")
            if not cq or str(cq["message"]["message_id"]) != str(msg_id):
                continue
            _call("answerCallbackQuery", callback_query_id=cq["id"])
            return cq["data"] == "approve"
    notify("⌛ انتهت مهلة الموافقة، لم يتم التنفيذ.")
    return False
