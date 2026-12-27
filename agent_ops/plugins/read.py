"""/read URL: open a public page, read its text, and summarise it in Arabic.

Public pages only: no login, no form submission. Private and local addresses are refused.
"""
import ipaddress
import socket
from urllib.parse import urlparse

COMMAND = "read"
DESCRIPTION = "يقرأ صفحة عامة ويلخصها بالعربية. مثال: /read https://www.youtube.com/@learn-Au-English"
MAX_CHARS = 6000


def _safe_url(raw):
    u = urlparse(raw.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        return None, "الرابط يجب أن يبدأ بـ http أو https."
    if u.hostname in ("localhost",) or u.hostname.endswith(".local"):
        return None, "لا أقرأ العناوين المحلية."
    try:
        for info in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return None, "لا أقرأ العناوين الداخلية."
    except socket.gaierror:
        return None, "تعذّر الوصول إلى اسم الموقع."
    return raw.strip(), None


def run(arg, summarize):
    url, err = _safe_url(arg or "")
    if err:
        return f"⚠️ {err}\nمثال: /read https://example.com"
    from browser_profile import open_page, guard
    pw, ctx, page = open_page(headed=False)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        guard(page)
        text = page.locator("body").inner_text(timeout=8000)
        title = page.title()
    except Exception as e:
        return f"⚠️ تعذّر فتح الصفحة: {e}"
    finally:
        ctx.close()
        pw.stop()
    text = " ".join(text.split())[:MAX_CHARS]
    if not text:
        return "⚠️ الصفحة لا تحتوي على نص يمكن قراءته."
    summary = summarize(
        "لخّص هذه الصفحة بالعربية في 5 نقاط كحد أقصى، واذكر أهم معلومة في البداية.\n"
        "قواعد صارمة: استخدم فقط ما هو موجود في النص أدناه. لا تذكر أي رقم (مشتركين، مشاهدات، "
        "سعر، تاريخ) إلا إذا ظهر حرفياً في النص. إذا لم يظهر رقم فقل: الرقم غير موجود في الصفحة.\n"
        f"العنوان: {title}\nالمحتوى:\n{text}")
    return f"📄 {title}\n\n{summary}\n\n🔗 {url}"
