"""'Ask Hisaab': a Strands agent that answers questions about one report.

The model is pluggable: Google Gemini (default) or Amazon Nova on Amazon Bedrock,
chosen with HISAAB_PROVIDER. The tools, prompt and safety rules are the same for both.

Design rules:
  * The model never does arithmetic. Every number comes from a tool in
    hisaab/tools.py, and each tool output is recorded so the answer can be
    checked against it (see evals/run_agent.py).
  * Requests for buy/sell tips are refused in code before any model runs, and
    PAN, phone numbers and emails are masked (hisaab/safety.py). On Bedrock, a
    Guardrail adds a second layer.
  * It answers in the language of the question (Hindi, Hinglish or English).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field

from . import tools as T
from .faithful import amounts_in, for_model, inr, script_matches, unsupported_amounts
from .safety import TIP_REPLY, is_tip_request, mask_pii

log = logging.getLogger("hisaab")
PROVIDER = os.environ.get("HISAAB_PROVIDER", "gemini")
MODEL_ID = os.environ.get("HISAAB_MODEL_ID") or (
    "gemini-3.5-flash-lite" if PROVIDER == "gemini" else "global.amazon.nova-2-lite-v1:0")
# Used when the first model is overloaded or too slow. The same checks apply to its answers.
FALLBACK_MODEL_ID = os.environ.get("HISAAB_FALLBACK_MODEL_ID", "gemini-3.1-flash-lite" if PROVIDER == "gemini" else "")
CALL_TIMEOUT_S = 10      # one model call; Gemini rejects anything shorter
REWRITE_UNTIL_S = 15     # no rewrite starts after this; API Gateway gives up at 30 seconds
REGION = os.environ.get("AWS_REGION", "ap-south-1")
GUARDRAIL_ID = os.environ.get("HISAAB_GUARDRAIL_ID")
GUARDRAIL_VERSION = os.environ.get("HISAAB_GUARDRAIL_VERSION", "DRAFT")

SYSTEM_PROMPT = """You are Hisaab, a plain-spoken assistant that explains ONE person's mutual fund statement.

Answer the exact question asked in your first sentence, using the matching field from a tool result
(for example "tax-free gain left" -> tax_free_long_term_gain_left_this_year). Add other figures only if
they help with that question.

Rules you must follow:
1. Every number you state must come from a tool result in this conversation. Never calculate, estimate,
   round differently or invent a figure. If no tool gives the number, say you cannot work it out.
2. Write rupee amounts exactly as the tool gives them, with Indian digit grouping, e.g. Rs 1,25,000.
3. You explain costs and tax rules for funds the person already holds. You never recommend buying or
   selling a particular stock, fund or other security, and you never predict markets. If asked, say that
   Hisaab does not give buy or sell tips, and offer what you can explain instead.
4. Moving money from a regular plan to the direct plan of the SAME fund, and booking gains inside the
   tax-free limit, are cost and tax facts you may explain, using the tools.
5. Reply in the language AND script the person used: Hindi in Devanagari gets Devanagari, Hinglish in
   Latin letters gets Hinglish, English gets English. Keep answers under 120 words.
   Use short sentences. End with one practical next step when there is one.
   Say what a figure means in everyday words. Never copy a tool's field name or mention a tool. In Hindi, translate
   everything except fund names, "Rs", SIP, XIRR and ELSS.
6. If asked about moving or selling a fund, always give the tax and the fee saved, for the date asked about.
7. Booking or harvesting gains: follow can_tax_free_gains_be_booked_now exactly. Tax figures are estimates of
   what is owed. If asked about tax paid, call portfolio_overview, give the estimated tax owed on the gains
   booked this year, and add that a fund statement doesn't show whether it has been paid.
8. Remind the person to check their fund's exit load and their own tax situation before acting
   when your answer involves selling.
"""


@dataclass
class Trace:
    calls: list[dict] = field(default_factory=list)

    def record(self, name: str, args: dict, result) -> None:
        self.calls.append({"tool": name, "args": args, "result": result})


def build_tools(report: dict, trace: Trace):
    from strands import tool

    @tool
    def portfolio_overview() -> str:
        """Headline numbers: value, money put in, gain, yearly return (XIRR), regular-plan cost per year and
        over 10 years, tax-free long-term gain left this tax year, and the Nifty 50 index fund comparison."""
        r = T.overview(report)
        trace.record("portfolio_overview", {}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    @tool
    def list_holdings() -> str:
        """Every fund held: plan (direct or regular), type, value, gain, yearly return and monthly SIP."""
        r = T.holdings(report)
        trace.record("list_holdings", {}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    @tool
    def recommended_actions() -> str:
        """The ranked list of things to do before 31 March: SIPs to redirect to direct plans, regular-plan
        units to switch inside the tax-free limit, gains to harvest, and switches to do later with dates. Give them in this order, each with its own tax."""
        r = T.action_list(report)
        trace.record("recommended_actions", {}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    @tool
    def switch_fund_cost(fund: str) -> str:
        """Tax today and fees saved if ALL of one regular-plan fund moved to its direct plan now, and how many
        of its units are still locked (ELSS). Use it for any "can I / why can't I switch" question.

        Args:
            fund: part of the fund's name, e.g. "Parag Parikh" or "HDFC Mid Cap".
        """
        r = T.switch_cost(report, fund)
        trace.record("switch_fund_cost", {"fund": fund}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    @tool
    def redirect_sip_saving(fund: str) -> str:
        """Saving from sending one fund's future SIP instalments to its direct plan instead (no tax).

        Args:
            fund: part of the fund's name.
        """
        r = T.sip_redirect(report, fund)
        trace.record("redirect_sip_saving", {"fund": fund}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    @tool
    def explain_term(term: str) -> str:
        """Plain-language meaning of a term: XIRR, direct plan, regular plan, LTCG, STCG, harvesting, ELSS,
        grandfathering, exit load, FIFO, tax year.

        Args:
            term: the word or phrase to explain.
        """
        r = T.explain(term)
        trace.record("explain_term", {"term": term}, r)
        return json.dumps(for_model(r), ensure_ascii=False)

    return [portfolio_overview, list_holdings, recommended_actions, switch_fund_cost, redirect_sip_saving,
            explain_term]


def gemini_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    name = os.environ.get("HISAAB_GEMINI_KEY_PARAM")
    if not name:
        raise RuntimeError("No Gemini API key configured")
    global _CACHED_KEY
    if not _CACHED_KEY:
        import boto3
        _CACHED_KEY = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    return _CACHED_KEY


_CACHED_KEY = ""


def _model(model_id: str):
    if PROVIDER == "gemini":
        from strands.models.gemini import GeminiModel
        return GeminiModel(client_args={"api_key": gemini_key(), "http_options": {"timeout": CALL_TIMEOUT_S * 1000}},
                           model_id=model_id,
                           params={"temperature": 0.1, "max_output_tokens": 700})
    from strands.models import BedrockModel
    kwargs = dict(model_id=model_id, region_name=REGION, temperature=0.1, max_tokens=700)
    if GUARDRAIL_ID:
        kwargs.update(guardrail_id=GUARDRAIL_ID, guardrail_version=GUARDRAIL_VERSION,
                      guardrail_trace="enabled", guardrail_redact_input=True,
                      guardrail_redact_input_message="[blocked]",
                      guardrail_redact_output=False, guardrail_latest_message=True)
    return BedrockModel(**kwargs)


def history_to_messages(history: list[dict]) -> list[dict]:
    msgs = []
    for turn in history[-6:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("text", ""))[:2000]
        if text:
            msgs.append({"role": role, "content": [{"text": text}]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


BLOCKED_REPLY = TIP_REPLY
WITHHELD_REPLY = {
    "English": "I could not match every amount in my answer to your report, so I'm not showing it. "
               "Please ask again about one fund or one number.",
    "Hinglish (Hindi in Latin letters)": "Mere jawab ki har rakam aapki report se match nahi hui, isliye main use nahi "
                                         "dikha raha. Kripya ek fund ya ek number ke baare mein phir se poochhiye.",
    "Hindi written in Devanagari script": "मेरे जवाब की हर रकम आपकी रिपोर्ट से मेल नहीं खाई, इसलिए मैं उसे नहीं दिखा रहा। "
                                          "कृपया एक फंड या एक संख्या के बारे में फिर से पूछिए।",
}


# What the reader would call each thing. They can't run a tool, so an answer never sends them to one.
_PLAIN_NAME = {"portfolio_overview": "report", "list_holdings": "fund list", "recommended_actions": "to-do list",
               "switch_fund_cost": "switch cost", "redirect_sip_saving": "SIP saving", "explain_term": "explanation"}
_TOOL_NAME = re.compile(r"[`'\"]?\b(" + "|".join(_PLAIN_NAME) + r"|list holdings)\b[`'\"]?")


def clean(result) -> str:
    """The model's answer with personal details masked and tool names written as plain words."""
    return mask_pii(_TOOL_NAME.sub(lambda m: _PLAIN_NAME[m.group(1).replace(" ", "_")], str(result).strip()))


_HINGLISH = re.compile(r"\b(hai|hain|kya|kitna|kitne|kitni|mera|meri|mere|mujhe|aap|kaise|kab|kyun|nahi|"
                       r"karu|karna|chahiye|paisa|bachat|kharcha|batao|bata|hoga|kaunsa|konsa)\b", re.IGNORECASE)


def reply_language(question: str) -> str:
    if re.search(r"[\u0900-\u097F]", question):
        return "Hindi written in Devanagari script"
    if len(_HINGLISH.findall(question)) >= 1:
        return "Hinglish (Hindi in Latin letters)"
    return "English"


def _first_answer(report: dict, question: str, history: list[dict], lang: str):
    """Ask the main model; if it is overloaded, slow or unreachable, ask the fallback model instead."""
    from strands import Agent, ModelRetryStrategy
    models = [m for m in (MODEL_ID, FALLBACK_MODEL_ID) if m]
    for i, model_id in enumerate(models):
        trace = Trace()
        agent = Agent(model=_model(model_id), tools=build_tools(report, trace),
                      system_prompt=SYSTEM_PROMPT + f"\nThis question is in {lang}. Reply only in {lang}.\n",
                      messages=history_to_messages(history), callback_handler=None,
                      retry_strategy=ModelRetryStrategy(max_attempts=1))
        try:
            return agent, trace, agent(f"{question}\n\n(Reply in {lang}.)"), model_id
        except Exception as e:  # noqa: BLE001 - any model failure moves on to the next model
            log.warning("model %s failed: %s", model_id, type(e).__name__)
            if i == len(models) - 1:
                raise


def ask(report: dict, question: str, history: list[dict] | None = None) -> dict:
    question = mask_pii(question[:1000])
    if is_tip_request(question):
        return {"answer": TIP_REPLY, "tools": [], "tool_results": [], "guardrail": True,
                "latency_s": 0.0, "usage": {}, "model": "rules"}
    history = [{**t, "text": mask_pii(str(t.get("text", "")))} for t in (history or [])]
    lang = reply_language(question)
    t0 = time.perf_counter()
    agent, trace, result, model_id = _first_answer(report, question, history, lang)

    def rewrite(request: str) -> str | None:
        """One more try at the answer, or None when there is no time left or the model fails."""
        nonlocal result
        if time.perf_counter() - t0 > REWRITE_UNTIL_S:
            return None
        try:
            result = agent(request)
        except Exception as e:  # noqa: BLE001 - keep the answer we have; the checks below still decide
            log.warning("rewrite failed: %s", type(e).__name__)
            return None
        return clean(result)

    text = clean(result)
    # Earlier turns in another language can pull the model off the question's script.
    relanguaged = False
    if text and not script_matches(text, lang):
        relanguaged = True
        text = rewrite(f"Rewrite your last answer entirely in {lang}. Keep every amount exactly as it is. "
                       "Use no other script.") or text
    # An amount the person typed in the question may be repeated; any other must come from a tool.
    tool_texts = [question] + [json.dumps(for_model(c["result"]), ensure_ascii=False) for c in trace.calls]
    bad = unsupported_amounts(text, tool_texts)
    retried = False
    if bad:
        retried = True
        text = rewrite("Some amounts in your answer (" + ", ".join(inr(b) for b in sorted(bad)) +
                       ") do not appear in any tool result. Rewrite the answer using only the exact "
                       "amounts from the tool results.") or text
        tool_texts = [question] + [json.dumps(for_model(c["result"]), ensure_ascii=False) for c in trace.calls]
        bad = unsupported_amounts(text, tool_texts)
    withheld = bool(bad)
    if withheld:        # still not traceable after a rewrite: show nothing rather than a wrong amount
        text = WITHHELD_REPLY[lang]
    latency = time.perf_counter() - t0
    stop = getattr(result, "stop_reason", None)
    guarded = stop == "guardrail_intervened"
    if guarded or not text:
        text = BLOCKED_REPLY
    usage = {}
    try:
        u = result.metrics.accumulated_usage
        usage = {"input_tokens": u.get("inputTokens", 0), "output_tokens": u.get("outputTokens", 0)}
    except AttributeError:
        pass
    return {"answer": text, "tools": [{"tool": c["tool"], "args": c["args"]} for c in trace.calls],
            "tool_results": [c["result"] for c in trace.calls], "guardrail": guarded,
            "latency_s": round(latency, 2), "usage": usage, "model": model_id,
            "checked": {"amounts": len(amounts_in(text)), "withheld": withheld,
                        "unsupported_amounts": sorted(bad), "retried": retried,
                        "language_ok": script_matches(text, lang), "relanguaged": relanguaged}}
