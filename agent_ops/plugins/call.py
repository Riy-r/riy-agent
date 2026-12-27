"""/call: placeholder. Telegram bots cannot place or receive voice calls.

Options that can do it, each needing a decision before building:
- Twilio or a SIP provider with a phone number (paid, per minute).
- WhatsApp Business Calling API (needs business verification and a public HTTPS webhook).
This plugin stays disabled until one is chosen.
"""
COMMAND = "call"
DESCRIPTION = "الاتصال الصوتي (غير مفعّل بعد، يحتاج اختيار مزود اتصال)"


def run(arg, summarize):
    return ("📞 الاتصال الصوتي غير مفعّل بعد.\n"
            "بوت Telegram لا يستطيع إجراء المكالمات. يلزم اختيار مزود اتصال (رقم هاتف مدفوع، "
            "أو WhatsApp Business) قبل البناء.")
