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
        # Video links are the most stable selector; titles come from their text.
        links = page.locator('a[href*="watch?v="]')
        titles = []
        for i in range(min(links.count(), 30)):
            t = (links.nth(i).get_attribute("title") or links.nth(i).inner_text() or "").strip()
            if t and t not in titles:
                titles.append(t)
            if len(titles) == 10:
                break
        if not titles:
            # Diagnostic: save a screenshot so we can see what YouTube served.
            shot = REPORT_DIR / "debug_videos_page.png"
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=False)
            notify(f"⚠️ لم أجد فيديوهات. الصفحة: {page.title()} — تم حفظ لقطة في {shot}")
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
