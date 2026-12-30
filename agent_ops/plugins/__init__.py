"""Plugin registry for the Telegram listener and the web UI.

A plugin is a module in this folder with COMMAND, DESCRIPTION and run(arg, summarize).
Plugins switched off in agent_ops/plugins_state.json are skipped by load().
"""
import importlib
import json
import pkgutil
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "plugins_state.json"


def disabled_plugins():
    try:
        return set(json.loads(STATE.read_text(encoding="utf-8")).get("disabled_plugins", []))
    except Exception:
        return set()


def load(include_disabled=False):
    off = set() if include_disabled else disabled_plugins()
    registry = {}
    for mod in pkgutil.iter_modules([str(Path(__file__).parent)]):
        m = importlib.import_module(f"{__name__}.{mod.name}")
        if hasattr(m, "COMMAND") and hasattr(m, "run") and m.COMMAND not in off:
            registry[m.COMMAND] = m
    return registry


def all_plugins():
    """Every plugin with its on/off state, for the settings page."""
    off = disabled_plugins()
    return [{"name": m.COMMAND, "description": m.DESCRIPTION, "enabled": m.COMMAND not in off}
            for m in load(include_disabled=True).values()]
