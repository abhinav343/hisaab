"""'Ask Hisaab': a Strands agent on Amazon Bedrock that answers questions about one report.

Design rules:
  * The model never does arithmetic. Every number comes from a tool in
    hisaab/tools.py, and each tool output is recorded so the answer can be
    checked against it (see evals/run_agent.py).
  * A Bedrock Guardrail blocks requests for buy/sell tips on specific
    securities and masks personal details.
  * It answers in the language of the question (Hindi, Hinglish or English).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from . import tools as T

MODEL_ID = os.environ.get("HISAAB_MODEL_ID", "global.amazon.nova-2-lite-v1:0")
REGION = os.environ.get("AWS_REGION", "ap-south-1")
GUARDRAIL_ID = os.environ.get("HISAAB_GUARDRAIL_ID")
GUARDRAIL_VERSION = os.environ.get("HISAAB_GUARDRAIL_VERSION", "DRAFT")

SYSTEM_PROMPT = """You are Hisaab, a plain-spoken assistant that explains ONE person's mutual fund statement.

Rules you must follow:
1. Every number you state must come from a tool result in this conversation. Never calculate, estimate,
   round differently or invent a figure. If no tool gives the number, say you cannot work it out.
2. Write rupee amounts exactly as the tool gives them, with Indian digit grouping, e.g. Rs 1,25,000.
3. You explain costs and tax rules for funds the person already holds. You never recommend buying or
   selling a particular stock, fund or other security, and you never predict markets. If asked, say that
   Hisaab does not give buy or sell tips, and offer what you can explain instead.
4. Moving money from a regular plan to the direct plan of the SAME fund, and booking gains inside the
   tax-free limit, are cost and tax facts you may explain, using the tools.
5. Reply in the language the person used (English, Hindi or Hinglish). Keep answers under 120 words.
   Use short sentences. End with one practical next step when there is one.
6. Remind the person to check their fund's exit load and their own tax situation before acting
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
        return json.dumps(r)

    @tool
    def list_holdings() -> str:
        """Every fund held: plan (direct or regular), type, value, gain, yearly return and monthly SIP."""
        r = T.holdings(report)
        trace.record("list_holdings", {}, r)
        return json.dumps(r)

    @tool
    def recommended_actions() -> str:
        """The ranked list of things to do before 31 March: SIPs to redirect to direct plans, regular-plan
        units to switch inside the tax-free limit, gains to harvest, and switches to do later with dates."""
        r = T.action_list(report)
        trace.record("recommended_actions", {}, r)
        return json.dumps(r)

    @tool
    def switch_fund_cost(fund: str) -> str:
        """Tax today and fees saved if ALL of one regular-plan fund moved to its direct plan now.

        Args:
            fund: part of the fund's name, e.g. "Parag Parikh" or "HDFC Mid Cap".
        """
        r = T.switch_cost(report, fund)
        trace.record("switch_fund_cost", {"fund": fund}, r)
        return json.dumps(r)

    @tool
    def redirect_sip_saving(fund: str) -> str:
        """Saving from sending one fund's future SIP instalments to its direct plan instead (no tax).

        Args:
            fund: part of the fund's name.
        """
        r = T.sip_redirect(report, fund)
        trace.record("redirect_sip_saving", {"fund": fund}, r)
        return json.dumps(r)

    @tool
    def explain_term(term: str) -> str:
        """Plain-language meaning of a term: XIRR, direct plan, regular plan, LTCG, STCG, harvesting, ELSS,
        grandfathering, exit load, FIFO, tax year.

        Args:
            term: the word or phrase to explain.
        """
        r = T.explain(term)
        trace.record("explain_term", {"term": term}, r)
        return json.dumps(r)

    return [portfolio_overview, list_holdings, recommended_actions, switch_fund_cost, redirect_sip_saving,
            explain_term]


def _model():
    from strands.models import BedrockModel
    kwargs = dict(model_id=MODEL_ID, region_name=REGION, temperature=0.1, max_tokens=700)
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


BLOCKED_REPLY = ("Hisaab does not give buy or sell tips on particular stocks or funds, or predict markets. "
                 "I can explain your own funds' costs, returns and tax, or what moving a regular plan to "
                 "direct would save.")


def ask(report: dict, question: str, history: list[dict] | None = None) -> dict:
    from strands import Agent
    trace = Trace()
    agent = Agent(model=_model(), tools=build_tools(report, trace), system_prompt=SYSTEM_PROMPT,
                  messages=history_to_messages(history or []), callback_handler=None)
    t0 = time.perf_counter()
    result = agent(question[:1000])
    latency = time.perf_counter() - t0
    text = str(result).strip()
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
            "latency_s": round(latency, 2), "usage": usage, "model": MODEL_ID}
