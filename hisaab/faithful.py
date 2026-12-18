"""Keep the assistant's numbers honest.

Tool results are handed to the model with rupee amounts already written the Indian way
("Rs 33,94,957"), so the model copies text instead of formatting numbers. After it answers,
every rupee amount in the answer is checked against the tool results.
"""
from __future__ import annotations

import re

_NOT_RUPEES = ("pct", "percent", "days", "number_of", "funds", "units", "count", "date")


def inr(x: float) -> str:
    n = int(round(abs(x)))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = head + "," + tail
    return ("-" if x < 0 else "") + "Rs " + s


def _is_rupee_key(key: str) -> bool:
    k = key.lower()
    if k.endswith("_on") or k == "when":
        return False
    return not any(k == w or k.endswith("_" + w) or k.startswith(w + "_") or f"_{w}_" in k for w in _NOT_RUPEES)


def for_model(obj, key: str = ""):
    """Copy of a tool result with rupee amounts as text and other numbers left alone."""
    if isinstance(obj, dict):
        return {k: for_model(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [for_model(v, key) for v in obj]
    if isinstance(obj, (int, float)) and not isinstance(obj, bool) and key and _is_rupee_key(key):
        return inr(obj)
    return obj


_AMOUNT = re.compile(r"(?:Rs\.?|₹|INR)\s*-?\s*([0-9][0-9,]*(?:\.\d+)?)", re.IGNORECASE)


def amounts_in(text: str) -> set[int]:
    return {int(round(float(m.replace(",", "")))) for m in _AMOUNT.findall(text)}


def unsupported_amounts(answer: str, tool_texts: list[str]) -> set[int]:
    """Rupee amounts in the answer that no tool result contains (0 is always allowed)."""
    known: set[int] = set()
    for t in tool_texts:
        known |= amounts_in(t)
    return {a for a in amounts_in(answer) if a and a not in known}


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN = re.compile(r"[A-Za-z]")
_MIXED_WORD = re.compile(r"[\u0900-\u0963][A-Za-z]|[A-Za-z][\u0900-\u0963]")   # e.g. "पोर्टfolio"


def script_matches(answer: str, language: str) -> bool:
    """Does the answer use the script the question was asked in?

    A Devanagari question needs a mostly Devanagari answer (fund names, "Rs" and terms like XIRR
    stay in Latin letters). English and Hinglish answers must contain no Devanagari. Arabic-script
    text is never right, and neither is a word that switches script halfway.
    """
    if _ARABIC.search(answer) or _MIXED_WORD.search(answer):
        return False
    deva = len(_DEVANAGARI.findall(answer))
    if "Devanagari" in language:
        latin = len(_LATIN.findall(answer))
        return deva >= 0.4 * (deva + latin)
    return deva == 0
