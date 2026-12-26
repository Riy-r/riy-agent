"""Scheduled read-only job: read recent videos from each YouTube channel and send one report.

No login and no posting. Run by the systemd timer (riyagent-daily.service).
Usage: python daily_check.py URL [URL ...]
Env: RIYAGENT_DIR (optional), TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID for notify().
"""
import sys
import re
from datetime import datetime
from pathlib import Path

from browser_profile import open_page, guard
from approvals import notify

REPORT_DIR = Path.home() / "riy-agent" / "reports"


DURATION = re.compile(r"^\d{1,2}(:\d{2}){1,2}$")
BADGES = {"New", "Short", "Shorts", "Live", "Premiere"}


def clean_title(raw: str) -> str:
    """Keep the title line; drop durations, view counts and badges."""
    for line in (raw or "").splitlines():
        line = line.strip()
        if line and not DURATION.match(line) and line not in BADGES and not re.match(r"^[\d.,KM]+ (views|مشاهدة)", line):
            return line
    return ""


def read_tab(page, channel_url, tab):
    page.goto(channel_url + tab, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    guard(page)
    links = page.locator('a[href*="watch?v="], a[href*="/shorts/"]')
    titles = []
    for i in range(min(links.count(), 40)):
        el = links.nth(i)
        t = clean_title(el.get_attribute("title") or el.inner_text())
        if t and t not in titles:
            titles.append(t)
        if len(titles) == 10:
            break
    return titles


def read_channel(page, channel_url):
    """Return up to 10 titles from videos and up to 10 from Shorts, combined."""
    titles = []
    for tab in ("/videos", "/shorts"):
        for t in read_tab(page, channel_url, tab):
            if t not in titles:
                titles.append(t)
    if not titles:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        shot = REPORT_DIR / f"debug_{channel_url.rsplit('/', 1)[-1]}.png"
        page.screenshot(path=str(shot))
        notify(f"⚠️ لم أجد فيديوهات في {channel_url}. لقطة شاشة: {shot}")
    return titles


def main(channel_urls):
    pw, ctx, page = open_page(headed=False)
    sections = []
    try:
        for url in channel_urls:
            try:
                titles = read_channel(page, url)
                body = "\n".join(f"{i+1}. {t}" for i, t in enumerate(titles)) or "لا توجد فيديوهات مقروءة."
                sections.append(f"📺 {url}\n{body}")
            except Exception as e:  # one channel failing must not stop the others
                sections.append(f"📺 {url}\n⚠️ خطأ: {e}")
    finally:
        ctx.close()
        pw.stop()

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    report = f"تقرير يومي — {stamp}\n\n" + "\n\n".join(sections)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"report_{stamp}.txt").write_text(report, encoding="utf-8")
    notify(report[:3900])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: daily_check.py URL [URL ...]")
    try:
        main(sys.argv[1:])
    except Exception as e:
        notify(f"⚠️ فشلت المهمة اليومية: {e}")
        raise
