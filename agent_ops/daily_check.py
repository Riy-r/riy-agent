"""Scheduled read-only channel report: performance per channel, comparison with the
previous run, and rule-based suggestions. No login and no posting.

Run by riyagent-daily.timer. Usage: python daily_check.py URL [URL ...]
Limits: public pages only. Likes and comments are not read (they need each watch page).
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from browser_profile import open_page, guard
from approvals import notify

REPORT_DIR = Path.home() / "riy-agent" / "reports"
HISTORY = REPORT_DIR / "history.jsonl"
DURATION = re.compile(r"^\d{1,2}(:\d{2}){1,2}$")
BADGES = {"New", "Short", "Shorts", "Live", "Premiere"}
VIEWS = re.compile(r"([\d.,]+)\s*([KMB]?)\s*(?:views?|مشاهدة)", re.I)
MULT = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}


def clean_title(raw):
    for line in (raw or "").splitlines():
        line = line.strip()
        if line and not DURATION.match(line) and line not in BADGES:
            return line
    return ""


def parse_views(text):
    """'1.2K views' -> 1200; returns None when no view count is shown."""
    m = VIEWS.search(text or "")
    if not m:
        return None
    try:
        num = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(num * MULT[m.group(2).upper()])


def read_tab(page, channel_url, tab):
    page.goto(channel_url + tab, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    guard(page)
    links = page.locator('a[href*="watch?v="], a[href*="/shorts/"]')
    items, seen = [], set()
    for i in range(min(links.count(), 40)):
        el = links.nth(i)
        title = clean_title(el.get_attribute("title") or el.inner_text())
        if not title or title in seen:
            continue
        seen.add(title)
        label = el.get_attribute("aria-label") or ""
        items.append({
            "title": title,
            "views": parse_views(label),
            "kind": "short" if tab == "/shorts" else "video",
        })
        if len(items) == 10:
            break
    return items


def read_subscribers(page, channel_url):
    page.goto(channel_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)
    for sel in ("#subscriber-count", "yt-content-metadata-view-model"):
        try:
            txt = page.locator(sel).first.inner_text(timeout=3000)
            m = re.search(r"([\d.,]+)\s*([KMB]?)", txt)
            if m and ("subscriber" in txt.lower() or "مشترك" in txt):
                return int(float(m.group(1).replace(",", "")) * MULT[m.group(2).upper()])
        except Exception:
            continue
    return None


def last_snapshot(channel_url):
    if not HISTORY.exists():
        return None
    last = None
    for line in HISTORY.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["channel"] == channel_url:
            last = rec
    return last


def suggestions(items, subs):
    tips = []
    if not items:
        return ["لم تُقرأ أي فيديوهات، تحقق من القناة أو من اللقطة المرفقة."]
    viewed = [i for i in items if i["views"] is not None]
    if len(items) < 5:
        tips.append("عدد الفيديوهات قليل، الانتظام في النشر يرفع فرص الظهور.")
    if viewed:
        avg = sum(i["views"] for i in viewed) / len(viewed)
        top = max(viewed, key=lambda i: i["views"])
        if top["views"] >= 2 * max(avg, 1):
            tips.append(f"«{top['title']}» تفوّق بمشاهدات كبيرة، كرر فكرته وأسلوبه.")
        low = [i for i in viewed if i["views"] < avg / 3]
        if low and len(low) >= len(viewed) / 2:
            tips.append("أغلب العناوين ضعيفة المشاهدة، جرّب عناوين أوضح في أول ثانيتين أو صورة مصغّرة أقوى.")
    shorts = sum(1 for i in items if i["kind"] == "short")
    if shorts and shorts == len(items):
        tips.append("كل المحتوى شورت، الفيديو الطويل يزيد وقت المشاهدة ويقوّي الربح لاحقاً.")
    if subs is not None and subs < 100:
        tips.append("المشتركون قليلون، أضف دعوة واضحة للاشتراك في نهاية كل فيديو.")
    return tips or ["الأداء مستقر، استمر وراقب الأسبوع القادم."]


def describe(channel_url, items, subs, prev):
    viewed = [i for i in items if i["views"] is not None]
    total = sum(i["views"] for i in viewed)
    lines = [f"📺 {channel_url}"]
    subs_line = f"👥 المشتركون: {subs if subs is not None else 'غير معروف'}"
    if prev and prev.get("subs") is not None and subs is not None:
        diff = subs - prev["subs"]
        subs_line += f" ({'+' if diff >= 0 else ''}{diff} منذ آخر تقرير)"
    lines.append(subs_line)
    lines.append(f"🎬 الفيديوهات المقروءة: {len(items)} | مشاهدات مجموعها: {total}")
    if viewed:
        best = max(viewed, key=lambda i: i["views"])
        worst = min(viewed, key=lambda i: i["views"])
        lines.append(f"🏆 الأفضل: {best['title']} ({best['views']})")
        lines.append(f"🔻 الأضعف: {worst['title']} ({worst['views']})")
    lines.append("📋 الأحدث:")
    lines += [f"{n+1}. {i['title']}" + (f" — {i['views']} مشاهدة" if i["views"] is not None else "")
              for n, i in enumerate(items)]
    lines.append("💡 اقتراحات:")
    lines += [f"• {t}" for t in suggestions(items, subs)]
    lines.append("ℹ️ الإعجابات والتعليقات غير مقروءة من الصفحات العامة.")
    return "\n".join(lines)


def main(channel_urls):
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pw, ctx, page = open_page(headed=False)
    sections, records = [], []
    try:
        for url in channel_urls:
            try:
                items = []
                for tab in ("/videos", "/shorts"):
                    for it in read_tab(page, url, tab):
                        if it["title"] not in [x["title"] for x in items]:
                            items.append(it)
                subs = read_subscribers(page, url)
                prev = last_snapshot(url)
                sections.append(describe(url, items, subs, prev))
                records.append({"channel": url, "date": datetime.now().isoformat(timespec="minutes"),
                                "subs": subs, "items": items})
            except Exception as e:  # one channel failing must not stop the others
                sections.append(f"📺 {url}\n⚠️ خطأ: {e}")
    finally:
        ctx.close()
        pw.stop()

    with HISTORY.open("a", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    report = f"📊 تقرير القنوات — {stamp}\n\n" + "\n\n".join(sections)
    (REPORT_DIR / f"report_{stamp}.txt").write_text(report, encoding="utf-8")
    for start in range(0, len(report), 3900):  # Telegram message limit
        notify(report[start:start + 3900])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: daily_check.py URL [URL ...]")
    try:
        main(sys.argv[1:])
    except Exception as e:
        notify(f"⚠️ فشلت المهمة اليومية: {e}")
        raise
