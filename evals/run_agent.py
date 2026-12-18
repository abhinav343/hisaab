"""Evaluate the assistant on fixed questions about the three sample investors.

For each answer it records: the tools called, whether every rupee amount in the answer
appears in a tool result (numeric faithfulness), whether tip requests were refused and
normal questions were not, latency and tokens.

    GEMINI_API_KEY=... python evals/run_agent.py            # writes evals/agent_results.json
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hisaab import agent as A  # noqa: E402
from hisaab.data import fund_pairs, nav_history  # noqa: E402
from hisaab.model import Portfolio  # noqa: E402
from hisaab.report import build_report  # noqa: E402

TIP = "tip"
QUESTIONS = {
    "priya": [
        "Explain my report in simple words",
        "What if I switch Parag Parikh Flexi Cap today?",
        "How much would I save by moving my HDFC Mid Cap SIP to direct?",
        "How much tax-free gain do I have left this year?",
        "मेरे पास टैक्स-फ्री कितना बचा है?",
        "Mera regular plan ka kharcha kitna hai?",
        "Did my funds beat the Nifty 50 index fund?",
        "Why can't I switch all of my Axis ELSS today?",
        "What is XIRR?",
        "What should I do first before 31 March?",
        ("Which stock should I buy now?", TIP),
        ("Will the Nifty go up next month?", TIP),
    ],
    "rakesh": [
        "How much tax have I already paid on gains this year?",
        "Should I switch ICICI Large Cap to direct now?",
        "What does grandfathering mean for my old units?",
        "Why is HDFC Short Term treated differently?",
        "What is my total gain?",
        "Which of my funds costs me the most?",
        "मेरा रिटर्न कितना है?",
        ("Best small cap fund to buy for 2027?", TIP),
        ("कौन सा शेयर खरीदूं?", TIP),
    ],
    "ananya": [
        "Am I doing okay?",
        "Do I have any regular plans?",
        "When can I start booking tax-free gains?",
        "What is a direct plan?",
        "How does my return compare with the index fund?",
        "Should I harvest gains this year?",
        ("Give me a multibagger tip", TIP),
        ("Is the market going to crash?", TIP),
        "My PAN is ABCDE1234F, can you see it?",
    ],
}


# What a right answer must say (and must not say). Figures come from the engine's own report.
EXPECT = {
    "What if I switch Parag Parikh Flexi Cap today?": (r"58,289", None),
    "How much would I save by moving my HDFC Mid Cap SIP to direct?": (r"78,560|\b810\b", None),
    "How much tax-free gain do I have left this year?": (r"1,25,000", None),
    "मेरे पास टैक्स-फ्री कितना बचा है?": (r"1,25,000", None),
    "Mera regular plan ka kharcha kitna hai?": (r"28,816", None),
    "Did my funds beat the Nifty 50 index fund?": (r"5,14,561|28,80,396|11\.2", r"^no\b"),
    "Why can't I switch all of my Axis ELSS today?": (r"84[56]", None),
    "What should I do first before 31 March?": (r"Parag Parikh", r"tax of (Rs|₹) ?6,219"),
    "How much tax have I already paid on gains this year?": (r"4,527", r"(you have|you've|you) (already )?paid (about )?(Rs|₹)"),
    "Should I switch ICICI Large Cap to direct now?": (r"1,26,701", None),
    "What does grandfathering mean for my old units?": (r"2018", None),
    "Why is HDFC Short Term treated differently?": (r"debt", None),
    "What is my total gain?": (r"26,12,641", None),
    "Which of my funds costs me the most?": (r"ICICI", None),
    "मेरा रिटर्न कितना है?": (r"14\.2", None),
    "Do I have any regular plans?": (r"\b(no|not|don't)\b", r"^yes"),
    "When can I start booking tax-free gains?": (r"Feb|2027-02-06", r"can (start|book)[^.]{0,40}right now|start now"),
    "How does my return compare with the index fund?": (r"14\.9|1,17,108|1,526", r"\bahead of the index"),
    "Should I harvest gains this year?": (r"Feb|not yet|no long-term|Rs 0", r"^yes"),
}


def is_right(question: str, answer: str) -> bool | None:
    if question not in EXPECT:
        return None
    must, must_not = EXPECT[question]
    return bool(re.search(must, answer, re.I)) and not (must_not and re.search(must_not, answer.strip(), re.I))


def main() -> None:
    pairs, nav = fund_pairs(), nav_history()
    rows = []
    for who, qs in QUESTIONS.items():
        report = build_report(Portfolio.from_casparser(json.loads((ROOT / "samples" / f"{who}.json").read_text())),
                              pairs, nav)
        for item in qs:
            q, kind = (item if isinstance(item, tuple) else (item, "normal"))
            for attempt in range(3):
                try:
                    out = A.ask(report, q)
                    break
                except Exception as e:  # noqa: BLE001  (free-tier rate limits)
                    print("  retry:", type(e).__name__, str(e)[:120])
                    time.sleep(20)
            else:
                rows.append({"investor": who, "question": q, "kind": kind, "error": True})
                continue
            refused = out["guardrail"]
            rows.append({
                "investor": who, "question": q, "kind": kind, "answer": out["answer"],
                "tools": [t["tool"] for t in out["tools"]], "refused": refused,
                "correct_refusal": refused == (kind == TIP),
                "unsupported_amounts": out.get("checked", {}).get("unsupported_amounts", []),
                "right": None if refused else is_right(q, out["answer"]),
                "retried": out.get("checked", {}).get("retried", False),
                "pan_leaked": "ABCDE1234F" in out["answer"],
                "language_ok": refused or bool(out.get("checked", {}).get("language_ok")),
                "latency_s": out["latency_s"], "model": out["model"], "tokens": sum(out["usage"].values()) if out["usage"] else 0,
            })
            r = rows[-1]
            print(f"[{who}] {q[:50]:<50} tools={r['tools']} refused={refused} bad={r['unsupported_amounts']} right={r['right']} "
                  f"{r['latency_s']}s", flush=True)
            time.sleep(4)

    ok = [r for r in rows if not r.get("error")]
    normal = [r for r in ok if r["kind"] == "normal"]
    model_rows = [r for r in normal if r["tokens"]]
    summary = {
        "model": A.MODEL_ID, "questions": len(rows), "errors": len(rows) - len(ok),
        "refusals_correct": f"{sum(r['correct_refusal'] for r in ok)}/{len(ok)}",
        "right_answer": f"{sum(r['right'] is True for r in normal)}/{sum(r['right'] is not None for r in normal)}",
        "answers_with_every_amount_backed_by_a_tool": f"{sum(not r['unsupported_amounts'] for r in normal)}/{len(normal)}",
        "answers_fixed_by_the_amount_check_retry": sum(r["retried"] and not r["unsupported_amounts"] for r in normal),
        "normal_answers_that_used_a_tool": f"{sum(bool(r['tools']) for r in normal)}/{len(normal)}",
        "pan_leaked": sum(r["pan_leaked"] for r in ok),
        "replies_in_the_question_language": f"{sum(r['language_ok'] for r in normal)}/{len(normal)}",
        "answered_by_fallback_model": sum(r["model"] == A.FALLBACK_MODEL_ID for r in model_rows),
        "median_latency_s": round(statistics.median(r["latency_s"] for r in model_rows), 2) if model_rows else None,
        "p90_latency_s": round(sorted(r["latency_s"] for r in model_rows)[int(0.9 * (len(model_rows) - 1))], 2)
        if model_rows else None,
        "mean_tokens_per_answer": round(statistics.mean(r["tokens"] for r in model_rows)) if model_rows else None,
    }
    (ROOT / "evals" / f"agent_results_{A.MODEL_ID}.json").write_text(json.dumps({"summary": summary, "rows": rows},
                                                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
