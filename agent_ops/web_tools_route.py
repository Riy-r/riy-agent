"""Web UI hook: answer tool questions with the shared tool brain, or return None to let
the normal orchestrator handle the message.

Called from web_server.py for every text message, after memory commands and before the orchestrator.
"""
import asyncio
import re

import agent_tools

TOOL_HINT = re.compile(
    r"(تقرير|القنوات|قنوات|قناتي|اتصل|اتصال|كالم|اقرأ|اقرا|لخص|لخّص|https?://|إضافة|إضافات|اضافة|اضافات|أوقف|اوقف|أطفئ|أطفئ|فعّل|فعل|تفعيل|إيقاف|ايقاف)", re.I)


async def maybe_tool_answer(text):
    if agent_tools.PENDING.get("call") or text.strip() in ("نعم", "yes", "Yes"):
        confirmed = agent_tools.confirm_pending(text)
        if confirmed is not None:
            return confirmed
    if not TOOL_HINT.search(text):
        return None
    return await asyncio.to_thread(agent_tools.tool_answer, text)
