"""POST /api/ask {id, question, history}: one question to the Hisaab assistant about one saved report."""
from __future__ import annotations

import json
import os

from handlers.common import body_of, count_ask, load_report, log, metric, response
from hisaab.agent import FALLBACK_MODEL_ID, ask

LIMIT = int(os.environ.get("ASKS_PER_REPORT", "25"))


def handler(event, _context):
    body = body_of(event)
    rid = str(body.get("id", ""))
    question = str(body.get("question", "")).strip()
    if not question:
        return response(400, {"error": "Type a question first."})
    item = load_report(rid) if rid else None
    if item is None:
        return response(404, {"error": "Report not found or expired."})
    if not count_ask(rid, LIMIT):
        return response(429, {"error": f"This report has used its {LIMIT} questions."})
    try:
        out = ask(item["report"], question, body.get("history") or [])
    except Exception:  # noqa: BLE001
        log.exception("ask failed")
        metric("AskError", 1)
        return response(502, {"error": "The assistant is not available right now. Please try again."})
    metric("AskLatency", out["latency_s"] * 1000, "Milliseconds")
    metric("AskTokens", sum(out["usage"].values()) if out["usage"] else 0)
    if out["guardrail"]:
        metric("QuestionRefused", 1)
    checked = out.get("checked") or {}
    if checked.get("unsupported_amounts"):
        metric("UnsupportedAmount", 1)
    if out["model"] == FALLBACK_MODEL_ID:
        metric("FallbackModelUsed", 1)
    log.info(json.dumps({"event": "ask", "id": rid, "model": out["model"], "tools": [t["tool"] for t in out["tools"]],
                         "latency_s": out["latency_s"], "guardrail": out["guardrail"], "usage": out["usage"],
                         "checked": checked}))
    return response(200, {"answer": out["answer"], "tools": out["tools"], "guardrail": out["guardrail"],
                          "checked": {k: checked[k] for k in ("amounts", "withheld") if k in checked},
                          "latency_s": out["latency_s"], "usage": out["usage"]})
