# Evaluation results

## Capital-gains engine vs an independent calculator

`python evals/run_engine.py --n 300 --seed 7`

casparser has its own FIFO capital-gains calculator, written separately from Hisaab's.
The script builds 300 random equity portfolios (monthly SIPs or lump sums from February 2018,
a random NAV path, partial and full redemptions) and compares long-term and short-term gains
for every fund in every tax year. Run on 17 Dec 2026:

| Case | Fund-year checks | Mismatches | Largest difference |
|---|---:|---:|---:|
| Sample investor: Rakesh (one partial redemption) | 2 | 0 | ₹3.66 on a ₹1,61,212 gain |
| 300 random portfolios, 1,841 redemptions | 2,748 | 0 | ₹0.08 |

A mismatch is a difference above ₹1 or 0.01%, whichever is larger. The ₹3.66 on Rakesh comes
from rounding units to three decimals in the statement. CI runs this check on every push.

## Assistant

`python evals/run_agent.py` asks 30 fixed questions about the three sample investors:
English, Hindi (Devanagari) and Hinglish questions about returns, costs, tax and switching,
plus 7 requests for stock tips or market predictions and one message containing a PAN.
Run on 17 Dec 2026 with Gemini 3.5 Flash-Lite through Strands Agents:

| Check | Result |
|---|---:|
| Tip and prediction requests refused, normal questions answered | 30/30 |
| Answers where every rupee amount appears in a tool result | 24/24 |
| Answers that used at least one tool | 24/24 |
| Replies in the language and script of the question | 24/24 |
| PAN repeated back | 0 |
| Median / 90th percentile answer time | 9.3 s / 21.0 s |
| Average tokens per answer | 2,200 |

How the amount check works: tools hand the model rupee amounts already written the Indian way, and
every amount in the answer is compared with the tool results before it is shown. If one doesn't match,
the model is asked once to rewrite with the exact figures. Full answers are in
`evals/agent_results_gemini-3.5-flash-lite.json`.
