"""Scheduled read-only channel report: performance per channel, comparison with the
previous run, and rule-based suggestions. No login and no posting.

Run by riyagent-daily.timer. Usage: python daily_check.py URL [URL ...]
Limits: public pages only. Likes and comments are not read (they need each watch page).
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import os as _os
from pathlib import Path as _P
def _load_env():
    """Read agent_ops/.env so this works when started by the web UI, not only by systemd."""
    f = _P(__file__).resolve().parent / '.env'
    if not f.exists():
        return
    for line in f.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.split('=', 1)
            _os.environ.setdefault(k.strip(), v.strip())
_load_env()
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


def read_tab(page, channel_url, tab, limit=5):
    page.goto(channel_url + tab, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector('a[href*="watch?v="], a[href*="/shorts/"]', timeout=8000)
    except Exception:
        pass  # empty tab: the loop below finds nothing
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
        href = el.get_attribute("href") or ""
        items.append({
            "title": title,
            "views": parse_views(label),
            "kind": "short" if tab == "/shorts" else "video",
            "url": "https://www.youtube.com" + href if href.startswith("/") else href,
        })
        if len(items) == limit:
            break
    return items


def _number(text):
    m = re.search(r"([\d][\d.,]*)\s*([KMB]?)", text or "", re.I)
    if not m:
        return None
    return int(float(m.group(1).replace(",", "")) * MULT[m.group(2).upper()])


def read_engagement(page, url):
    """Views, likes and comments from a watch page. None where YouTube hides them."""
    out = {"views": None, "likes": None, "comments": None}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector('like-button-view-model button, button[aria-label*="like" i]', timeout=8000)
        except Exception:
            pass
        html = page.content()
        vm = re.search(r'"viewCount":\{"simpleText":"([^"]+)"', html) or re.search(r'"viewCount":"(\d+)"', html)
        out["views"] = _number(vm.group(1)) if vm else None
        label = page.locator('like-button-view-model button, button[aria-label*="like" i]').first.get_attribute("aria-label", timeout=3000) or ""
        out["likes"] = _number(label.replace("like this video", "").replace("لايك", "")) if label else None
        page.evaluate("window.scrollTo(0, 900)")
        try:
            ctext = page.locator("#count .count-text, ytd-comments-header-renderer #count").first.inner_text(timeout=4000)
            out["comments"] = _number(ctext)
        except Exception:
            pass
    except Exception:
        pass
    return out


def read_subscribers(page, channel_url):
    page.goto(channel_url, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("#subscriber-count, yt-content-metadata-view-model", timeout=8000)
    except Exception:
        pass
    try:
        body = page.locator("body").inner_text(timeout=5000) + "\n" + page.content()
    except Exception:
        return None
    m = re.search(r"([\d][\d.,]*)\s*([KMB]?)\s+subscribers", body, re.I)
    if not m:
        m = re.search(r"([\d][\d.,]*)\s*([KMB]?)\s+مشترك", body)
    return int(float(m.group(1).replace(",", "")) * MULT[m.group(2).upper()]) if m else None

def last_snapshot(channel_url, min_age_days=6):
    """Latest record for this channel that is at least `min_age_days` old (a previous weekly run)."""
    if not HISTORY.exists():
        return None
    cutoff = datetime.now() - timedelta(days=min_age_days)
    last = None
    for line in HISTORY.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["channel"] == channel_url and datetime.fromisoformat(rec["date"]) <= cutoff:
            last = rec
    return last



def rate(item):
    """Like rate = likes / views, or None when either is missing."""
    if item.get("likes") is None or not item.get("views"):
        return None
    return item["likes"] / item["views"]


def suggestions(items, subs, prev_items):
    tips = []
    if not items:
        return ["لم تُقرأ أي فيديوهات، تحقق من القناة أو من اللقطة المرفقة."]
    if all(i.get("views") is None and i.get("likes") is None for i in items):
        return ["لم تُقرأ أرقام المشاهدات أو الإعجابات، لا يمكن تقييم الأداء من هذا التشغيل."]
    with_views = [i for i in items if i.get("views")]
    rated = [i for i in items if rate(i) is not None and i["views"] >= 20]
    if with_views:
        avg_views = sum(i["views"] for i in with_views) / len(with_views)
        top = max(with_views, key=lambda i: i["views"])
        if top["views"] >= 2 * avg_views:
            tips.append(f"«{top['title'][:40]}» تفوّق بمشاهدات تقارب ضعف المتوسط، كرّر فكرته وأسلوب بدايته.")
        weak = [i for i in with_views if i["views"] < avg_views / 3]
        if weak and len(weak) >= len(with_views) / 2:
            tips.append("أغلب الفيديوهات أقل من ثلث المتوسط، جرّب عناوين أوضح وصورة مصغّرة أقوى.")
    if rated:
        avg_rate = sum(rate(i) for i in rated) / len(rated)
        best = max(rated, key=rate)
        if rate(best) > 1.5 * avg_rate:
            tips.append(f"نسبة الإعجاب في «{best['title'][:40]}» أعلى بكثير، المشاهدون يحبون هذا النوع.")
        if avg_rate < 0.03:
            tips.append("نسبة الإعجاب منخفضة عموماً، أضف دعوة واضحة للتفاعل في بداية الفيديو أو نهايته.")
    commented = [i for i in items if (i.get("comments") or 0) > 0]
    if items and not commented:
        tips.append("لا توجد تعليقات تقريباً، اطرح سؤالاً مفتوحاً في الوصف وفي التعليق المثبّت.")
    shorts = sum(1 for i in items if i["kind"] == "short")
    if shorts and shorts == len(items):
        tips.append("كل المحتوى شورت، أضف فيديو أطول أسبوعياً لزيادة وقت المشاهدة.")
    if subs is not None and subs < 100:
        tips.append("المشتركون قليلون، اذكر الاشتراك بعبارة محددة في نهاية كل فيديو.")
    if prev_items:
        prev_titles = {i["title"] for i in prev_items}
        new = [i for i in items if i["title"] not in prev_titles]
        if not new:
            tips.append("لم يُضف أي فيديو جديد منذ التقرير الأسبوعي السابق، حافظ على الجدول.")
        else:
            tips.append(f"أُضيف {len(new)} فيديو جديد منذ التقرير السابق، راقب أداءها في الأسبوع القادم.")
    return tips or ["لا توجد ملاحظات واضحة من هذه الأرقام، استمر على نفس الجدول."]


def describe(channel_url, items, subs, prev):
    total_views = sum(i.get("views") or 0 for i in items)
    total_likes = sum(i["likes"] for i in items if i.get("likes") is not None)
    total_comments = sum(i["comments"] for i in items if i.get("comments") is not None)
    lines = [f"📺 {channel_url}"]
    subs_line = f"👥 المشتركون: {subs if subs is not None else 'غير معروف'}"
    if prev and prev.get("subs") is not None and subs is not None:
        diff = subs - prev["subs"]
        subs_line += f" ({'+' if diff >= 0 else ''}{diff} منذ التقرير السابق)"
    lines.append(subs_line)
    lines.append(f"👁 المشاهدات: {total_views} | 👍 الإعجابات: {total_likes} | 💬 التعليقات: {total_comments}")
    rated = [i for i in items if rate(i) is not None]
    if rated:
        lines.append(f"📈 متوسط نسبة الإعجاب: {100 * sum(rate(i) for i in rated) / len(rated):.1f}%")
    shown = sorted(items, key=lambda i: i.get("views") or 0, reverse=True)[:10]
    lines.append(f"🎬 أفضل {len(shown)} فيديوهات من أصل {len(items)} (حسب المشاهدات):")
    for n, i in enumerate(shown):
        parts = [f"{i.get('views') or 0} مشاهدة"]
        if i.get("likes") is not None:
            parts.append(f"{i['likes']} إعجاب")
        if i.get("comments") is not None:
            parts.append(f"{i['comments']} تعليق")
        lines.append(f"{n+1}. {i['title'][:60]} — " + "، ".join(parts))
    lines.append("💡 اقتراحات:")
    lines += [f"• {t}" for t in suggestions(items, subs, prev.get("items") if prev else None)]
    lines.append("ℹ️ المشاركات (shares) لا تظهر في الصفحات العامة، لذلك لا تُحسب.")
    return "\n".join(lines)


def main(channel_urls):
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pw, ctx, page = open_page(headed=False)
    sections, records = [], []
    try:
        for url in channel_urls:
            try:
                if os.environ.get("YOUTUBE_API_KEY"):
                    from youtube_api import channel_report
                    rep = channel_report(url)
                    subs, items = rep["subs"], rep["items"]
                    prev = last_snapshot(url)
                    sections.append(describe(url, items, subs, prev))
                    records.append({"channel": url, "date": datetime.now().isoformat(timespec="minutes"),
                                    "subs": subs, "items": items})
                    continue
                items = []
                for tab in ("/videos", "/shorts"):
                    for it in read_tab(page, url, tab, limit=5):
                        if it["title"] not in [x["title"] for x in items]:
                            items.append(it)
                for it in items:
                    if it.get("url"):
                        it.update(read_engagement(page, it["url"]))
                subs = read_subscribers(page, url)
                prev = last_snapshot(url)
                sections.append(describe(url, items, subs, prev))
                records.append({"channel": url, "date": datetime.now().isoformat(timespec="minutes"),
                                "subs": subs, "items": items})
            except Exception as e:  # one channel failing must not stop the others
                sections.append(f"📺 {url}\n⚠️ خطأ: {e}")
    finally:
        for closer in (ctx.close, pw.stop):
            try:
                closer()
            except Exception:
                pass  # browser already closed; the report itself is what matters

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
