# Hisaab 2026

**Your mutual funds' year in one page, and a short list of things to do before 31 March.**

Upload the Consolidated Account Statement (CAS) PDF that CAMS or KFintech emails you. Hisaab
reads every transaction and tells you four things:

1. **Your real return.** XIRR across all your funds, and what the same rupees on the same dates
   would be worth in a plain Nifty 50 index fund.
2. **What regular plans cost you.** Each regular plan holds the same shares as its direct twin but
   charges more every year to pay a distributor. Hisaab measures that gap fund by fund from AMFI
   NAVs and shows what it adds up to over ten years.
3. **Tax-free gain left this year.** Long-term gains on equity funds are tax-free up to ₹1,25,000 a
   tax year, and the unused part is lost on 31 March. Hisaab works out what you've used and what's left.
4. **What to do, ranked by rupees.** Move SIPs to direct plans (no tax), switch units to direct
   inside the tax-free limit, book gains to reset your cost price, book losses, and schedule the
   rest for after 1 April. ELSS lock-ins, first-in-first-out matching and pre-2018 grandfathering
   are handled.

Then you can **ask questions** about your own report, in English or Hindi, and get answers that only
quote numbers from your report.

## Who it's for

India has over 5 crore mutual fund investors. Most first heard of a fund from a bank or an agent and
are in regular plans without knowing it, and almost nobody tracks the ₹1,25,000 tax-free limit.
Doing this by hand takes a spreadsheet, the statement, AMFI NAV files and the tax rules. Hisaab
takes the PDF and two minutes.

## How it works

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| CF[CloudFront]
  CF -->|static site| WB[(S3: web)]
  CF -->|/api/*| API[API Gateway HTTP API]
  U -->|presigned POST| UP[(S3: uploads<br/>deleted after reading,<br/>1-day lifecycle)]
  API --> L1[Lambda: api<br/>parse + analyse]
  API --> L2[Lambda: ask<br/>Strands agent]
  L1 --> UP
  L1 --> DB[(DynamoDB<br/>reports, 30-day TTL)]
  L2 --> DB
  L2 -->|key from SSM<br/>Parameter Store| GM[Gemini 3.5 Flash-Lite<br/>or Amazon Nova on Bedrock]
  EB[EventBridge Scheduler<br/>nightly] --> L3[Lambda: navrefresh]
  L3 -->|Nifty 50 NAVs| DA[(S3: data)]
  L1 --> DA
```

- **Engine** (`hisaab/`, pure Python, standard library only): CAS loader, XIRR, FIFO lots, tax
  view, regular-plan cost, index comparison and the action planner. It returns one JSON report.
- **Assistant** (`hisaab/agent.py`): an agent built with [Strands Agents](https://strandsagents.com),
  AWS's open-source agent SDK, with six tools that read the report (`portfolio_overview`,
  `list_holdings`, `recommended_actions`, `switch_fund_cost`, `redirect_sip_saving`, `explain_term`).
  It does no arithmetic of its own. It runs on Google Gemini 3.5 Flash-Lite, or on Amazon Nova through
  Amazon Bedrock with a Bedrock Guardrail by setting the stack's `Provider` parameter to `bedrock`.
- **Safety rules in code** (`hisaab/safety.py`): requests for buy/sell tips or market predictions
  (English, Hindi, Hinglish) are refused before any model is called, and PAN, phone numbers and
  emails are masked in questions and answers.
- **Infrastructure** (`template.yaml`, AWS SAM): everything above in one stack in `ap-south-1`, with
  X-Ray tracing, CloudWatch metrics (latency, tokens, refused questions) and API throttling. The model
  API key lives in SSM Parameter Store as a SecureString, never in code.

### Privacy

- The PDF goes straight from the browser to S3 with a presigned POST that expires in five minutes.
  It is read once and then deleted; the bucket also expires anything left after a day.
- The password is used only in memory to open the PDF and is never stored or logged.
- No name, PAN, email, phone, address or folio number is kept. A saved report holds fund names,
  units and amounts only, and expires after 30 days.

## Accuracy

`evals/run_engine.py` compares Hisaab's capital gains with casparser's own, independently written
FIFO calculator on 300 random portfolios. Results are in [evals/RESULTS.md](evals/RESULTS.md):
2,748 fund-year checks, no mismatches, largest difference ₹0.08. CI runs it on every push.

`evals/run_agent.py` asks the assistant 30 fixed questions in English, Hindi and Hinglish. All 7 tip
requests were refused and all other questions answered; every rupee amount in every answer came from a
tool; every reply matched the question's language. Median answer time 9.3 seconds.

## Run it locally

```bash
pip install casparser==1.5.0
python scripts/dev_server.py         # http://127.0.0.1:5560, the three sample investors work offline
python -m hisaab my-cas.pdf PASSWORD # or print a report in the terminal
pytest -q
```

The assistant needs a Gemini API key in `GEMINI_API_KEY` (or `HISAAB_PROVIDER=bedrock` and AWS
credentials with Bedrock access).

## Deploy

```bash
python scripts/build_lambda.py       # app code + two Lambda layers, no Docker needed
aws ssm put-parameter --name /hisaab/gemini-api-key --type SecureString --value "$GEMINI_API_KEY"
sam deploy --guided                  # stack name: hisaab, region: ap-south-1
pwsh scripts/deploy_web.ps1          # upload web/ and refresh CloudFront
```

## Data and credits

- [casparser](https://github.com/codereverser/casparser) (MIT) reads CAMS/KFintech PDFs.
- Direct/regular pairs and expense gaps come from the
  [Direct vs Regular](https://abhinav343.github.io/direct-vs-regular/) study, built from AMFI NAVs.
- Nifty 50 index fund NAVs: AMFI via [mfapi.in](https://www.mfapi.in/).

The sample investors (Priya, Rakesh, Ananya) are made up; their transactions use real NAVs.

Hisaab explains costs and tax rules for funds you already hold. It is not investment advice and
never recommends what to buy.
