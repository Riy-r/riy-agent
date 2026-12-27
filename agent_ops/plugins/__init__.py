"""Plugin registry for the Telegram agent.

A plugin is a module in this folder with three names:
  COMMAND      the Telegram command it answers to, e.g. "read" for /read
  DESCRIPTION  one line shown by /help
  run(arg, summarize) -> str   returns the text to send back

`summarize(text) -> str` is the LLM helper the listener passes in. Plugins never
receive the bot token or the chat id.
"""
import importlib
import pkgutil
from pathlib import Path


def load():
    registry = {}
    for mod in pkgutil.iter_modules([str(Path(__file__).parent)]):
        m = importlib.import_module(f"{__name__}.{mod.name}")
        if hasattr(m, "COMMAND") and hasattr(m, "run"):
            registry[m.COMMAND] = m
    return registry
