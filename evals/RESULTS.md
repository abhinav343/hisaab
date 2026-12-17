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
