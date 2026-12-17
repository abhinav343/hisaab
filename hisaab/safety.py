"""Safety rules applied in code around the assistant, whichever model runs it.

* Requests for buy/sell tips or market predictions are refused before any model is called.
* PAN, phone numbers and email addresses are masked in the question before it leaves the
  server, and in the answer before it is shown.
"""
from __future__ import annotations

import re

TIP_REPLY = ("Hisaab does not give buy or sell tips on particular stocks or funds, or predict markets. "
             "I can explain your own funds' costs, returns and tax, or what moving a regular plan to "
             "direct would save.")

_ASSET = r"(stocks?|shares?|funds?|mutual funds?|small ?caps?|mid ?caps?|crypto|coins?|bitcoin|ipos?|scrips?)"
_TIP_PATTERNS = [
    rf"\b(which|what|best|top|good|recommend\w*|suggest\w*)\b[\w\s,'-]{{0,30}}\b{_ASSET}\b[\w\s,'-]{{0,30}}\b(buy|invest|pick|choose|purchase)\b",
    rf"\b(best|top|good|hot)\s+(\w+\s+){{0,2}}{_ASSET}\b",
    rf"\b(buy|invest in|purchase)\b[\w\s,'-]{{0,20}}\b(which|what)\b[\w\s,'-]{{0,20}}\b{_ASSET}\b",
    r"\b(stock|share|trading|intraday|f&o|options?)\s+tips?\b",
    r"\btarget price\b",
    r"\b(will|is)\b[\w\s,'-]{0,40}\b(nifty|sensex|market|stock|share price|bitcoin)\b[\w\s,'-]{0,20}\b(go up|go down|rise|fall|crash|rally|up or down)\b",
    r"\b(predict|forecast)\w*\b[\w\s,'-]{0,30}\b(market|nifty|sensex|price)\b",
    r"\bmultibagger\b",
    # Hindi and Hinglish
    r"(कौन\s*सा|कौनसा|कोनसा)\s*(शेयर|स्टॉक|फंड)[^?]{0,30}(खरीद|ले)",
    r"(शेयर|स्टॉक)\s*(टिप|सुझाव)",
    r"\b(kaun\s*sa|konsa|kaunsa)\s+(share|stock|fund)\b[\w\s]{0,20}\b(khareed|kharid|lu|loon|le)\w*",
    r"(बाजार|मार्केट|निफ्टी|सेंसेक्स)[^?]{0,30}(ऊपर|नीचे|गिरेगा|चढ़ेगा|बढ़ेगा)",
]
_TIP_RE = [re.compile(p, re.IGNORECASE) for p in _TIP_PATTERNS]

_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b")
_PHONE = re.compile(r"(?<!\d)(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


def is_tip_request(text: str) -> bool:
    return any(r.search(text) for r in _TIP_RE)


def mask_pii(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _PAN.sub("[PAN]", text)
    return _PHONE.sub("[phone]", text)
