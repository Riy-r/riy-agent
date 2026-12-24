"""Persistent Playwright browser profile for RiyAgent.

Keeps cookies and sessions between runs so the agent does not sign in every time.
Passwords are never read or stored here; the first login is done by the user
in a headed run (HEADED=1), then the profile keeps the session.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(os.environ.get("RIYAGENT_DIR", Path.home() / "riy-agent"))
PROFILE_DIR = BASE_DIR / "browser_profile"
LOGIN_HINTS = ("accounts.google.com", "/login", "signin", "checkpoint", "challenge")


class NeedsApproval(Exception):
    """Raised when a site asks for sign-in, 2FA or a checkpoint."""


def open_page(headed: bool | None = None):
    headed = bool(int(os.environ.get("HEADED", "0"))) if headed is None else headed
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE_DIR), headless=not headed, viewport={"width": 1280, "height": 900}
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return pw, ctx, page


def guard(page):
    """Stop before acting if the page looks like a login or checkpoint."""
    url = page.url.lower()
    if any(h in url for h in LOGIN_HINTS):
        raise NeedsApproval(f"login or checkpoint required: {page.url}")
