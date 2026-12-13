# ADPULSE AI — Autonomous Multimodal Marketing Intelligence & Budget Optimization Agent

**Don't Chase Clicks. Fund Outcomes.**

## Architecture Overview

ADPULSE AI is a coordinated 6-agent system backed by deterministic SQLite/Pandas analytics, PIL/OpenCV multimodal creative inspection, a guardrail verification engine, and an independent red-team auditor:

1. **Strategy Agent (`code/agent/strategy_agent.py`)**: Parses natural-language requests and structured CSV fields into a validated `DecisionSpec` Pydantic model, extracting minimum outcome floors, effective-dated shared caps, effective-dated signed contribution terms, fixed booking blocks/bundles, unresolved cohort worst-case rules, and test budget specs.
2. **Data Intelligence Agent (`code/agent/data_agent.py`)**: Retrieves campaign briefs (`dataset/campaign_briefs/*.md`), case scopes (`case_scopes.sqlite`), ad catalogs (`ads.sqlite`), ad limits (`ad_limits.sqlite`), and point-in-time delivery, outcome, and secondary metric reports (`<= as_of`), recording every source in an `EvidenceLedger`.
3. **Creative Vision Agent (`code/agent/creative_agent.py`)**: Inspects local image assets (PIL) and video assets + segment engagement (`opencv-python-headless`, `video_segment_metrics.sqlite`), with optional Vision-Language Model (VLM) critique when API keys are configured.
4. **Performance Scientist Agent (`code/agent/experiment_agent.py`)**: Analyzes completed A/B comparisons (`ab_tests.sqlite`) and proposes follow-up A/B tests with `estimated_cost_usd`, `available_for_test_usd`, and `fits_budget` checks.
5. **Budget Optimizer Agent (`code/agent/optimizer_agent.py`)**: Implements exact objective formulas (`cost_per_outcome`, `max_confirmed_outcomes`, `net_value`, fixed blocks, and full-budget alternatives), leaving unsupported spend unallocated.
6. **Independent Auditor (`code/agent/auditor_agent.py`)**: Independently verifies budget reconciliation, scope/ad eligibility, secondary guardrails, shared caps, and evidence coverage before emitting `output.csv`.

## Setup & Reproduction

```bash
pip install -r code/requirements.txt
```

### Reproduce `output.csv` and Evaluation Reports

Run from the repository root:

```bash
python code/main.py
```

This generates:
- `output.csv` at the repository root (500 scored cases)
- `code/traces/*.json` (per-case agent traces)
- `code/evaluation/evaluation.md` (per-case evaluator verdicts)
- `code/evaluation/usage_report.md` (token usage & cost report)

To validate against the 37 sample requests:

```bash
python code/main.py --sample
```

To launch the optional Streamlit dashboard:

```bash
streamlit run code/dashboard/app.py
```

## How Comparisons & Evaluation Work

- **Comparisons**: Completed A/B tests in `ab_tests.sqlite` are filtered by `reported_on <= as_of` and joined to point-in-time outcome and secondary reports. Proposed tests are generated when requested or when cohorts have zero settled outcomes, including exact arm costs and setup fees.
- **Evaluator (`code/evaluation/evaluator.py`, `code/evaluation/run_eval.py`)**: Independently verifies CSV schema, row counts, JSON validity, budget reconciliation (`allocated + unallocated == budget_usd`), scope eligibility, secondary guardrail compliance, evidence coverage, and agent trace completeness.

## Model Costs & Nondeterminism

- When `GEMINI_API_KEY` or `OPENAI_API_KEY` is set, Strategy, Creative Vision, Synthesis, and LLM-as-a-Judge use the configured API models and log exact token counts in `evaluation/usage_report.md`.
- When no external API key is present, ADPULSE AI runs in deterministic `local-fallback` mode with 0 paid API tokens and 100% reproducible outputs.
