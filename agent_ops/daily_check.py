"""Scheduled test job: read a YouTube channel's public videos and send a report.

Read-only: no login, no posting. Run by a systemd timer (see riyagent-daily.timer).
Usage: python daily_check.py https://www.youtube.com/@Riy.A_lovablestories
"""
import re
import sys
from datetime import datetime
from pathlib import Path

from browser_profile import open_page, guard
from approvals import notify

REPORT_DIR = Path.home() / "riy-agent" / "reports"


def main(channel_url: str):
    pw, ctx, page = open_page(headed=False)
    try:
        page.goto(channel_url + "/videos", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        guard(page)
        titles = page.locator("a#video-title-link, a#video-title").all_inner_texts()[:10]
        titles = [t.strip() for t in titles if t.strip()]
    finally:
        ctx.close()
        pw.stop()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    lines = [f"تقرير {channel_url} — {stamp}", f"عدد الفيديوهات المقروءة: {len(titles)}"]
    lines += [f"{i+1}. {t}" for i, t in enumerate(titles)]
    report = "\n".join(lines)
    (REPORT_DIR / f"report_{stamp}.txt").write_text(report, encoding="utf-8")
    notify(report[:3900])


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as e:  # report failures instead of failing silently
        notify(f"⚠️ فشلت المهمة اليومية: {e}")
        raise
