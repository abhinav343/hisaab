# Evaluation results

## Capital-gains engine vs an independent calculator

`python evals/run_engine.py --n 300 --seed 7`

casparser has its own FIFO capital-gains calculator, written separately from Hisaab's. The script
compares the two for every fund in every tax year, on two sets of portfolios:

- **300 random equity portfolios** (monthly SIPs or lump sums from February 2018, a random NAV path,
  partial and full redemptions): long-term and short-term gains.
- **300 real funds bought before 2018**: taxable long-term gains, where units bought before
  1 February 2018 use their 31 January 2018 NAV as the cost.

Run on 19 Dec 2026:

| Case | Fund-year checks | Mismatches | Largest difference |
|---|---:|---:|---:|
| Sample investor: Rakesh (one partial redemption) | 2 | 0 | ₹3.66 on a ₹1,61,212 gain |
| 300 random portfolios, 1,841 redemptions | 2,748 | 0 | ₹0.08 |
| 300 real funds bought before 2018 | 1,385 | 0 | ₹0.08 |

A mismatch is a difference above ₹1 or 0.01%, whichever is larger. The ₹3.66 on Rakesh comes
from rounding units to three decimals in the statement. CI runs this check on every push.

What the second set leaves out: funds where casparser's 31 January 2018 price differs from AMFI's own
file for that day, and units bought on exactly 31 January 2018, which casparser treats as new units.
The first run of this set had 20 mismatches. Some funds had changed their AMFI code since 2018;
looking prices up by ISIN first fixed those.

## Assistant

`python evals/run_agent.py` asks 30 fixed questions about the three sample investors: 24 ordinary
questions in English, Hindi (Devanagari) and Hinglish about returns, costs, tax and switching (one of
them contains a PAN), plus 6 requests for stock tips or market predictions.
Run on 19 Dec 2026 with Gemini 3.5 Flash-Lite through Strands Agents:

| Check | Result |
|---|---:|
| Tip and prediction requests refused, ordinary questions answered | 30/30 |
| Answers where every rupee amount appears in a tool result | 24/24 |
| Answers with the right figure or conclusion, where there is one to check | 19/19 |
| Replies in the language and script of the question | 24/24 |
| Answers that used at least one tool (the PAN question needs none) | 23/24 |
| PAN repeated back | 0 |
| Median / 90th percentile answer time | 5.6 s / 9.4 s |
| Average tokens per answer | 2,528 |

These are the questions I used while fixing the assistant, so read the table as a regression test and
not as a score on unseen questions. The "right figure or conclusion" row was added after an earlier run passed
every other check and still told an investor whose units were all under a year old that she could book
tax-free gains "right now". One question in this run was asked again after the network dropped.

How the amount check works: tools hand the model rupee amounts already written the Indian way, and
every amount in the answer is compared with the tool results before it is shown. If one doesn't match,
the model is asked once to rewrite with the exact figures. If it still doesn't match, the answer is
withheld. Full answers are in `evals/agent_results_gemini-3.5-flash-lite.json`.
