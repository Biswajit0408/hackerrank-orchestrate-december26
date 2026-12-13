"""Evaluation runner: generates evaluation/evaluation.md and evaluation/usage_report.md."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from config import CONFIG, EVAL_DIR, MARKETING_REQUESTS_CSV, OUTPUT_CSV, SAMPLE_OUTPUT_CSV, SAMPLE_REQUESTS_CSV
from evaluation.evaluator import evaluate_csv_against_requests


def write_evaluation_markdown(report: dict[str, Any], out_path: Path) -> None:
    lines = [
        "# ADPULSE AI — Evaluation Report",
        "",
        f"- **Total Cases Evaluated:** {report['total_cases']}",
        f"- **Passed Cases:** {report['passed_cases']}",
        f"- **Failed Cases:** {report['failed_cases']}",
        f"- **Schema Errors:** {len(report['schema_errors'])}",
    ]
    if report.get("sample_alignment"):
        sa = report["sample_alignment"]
        lines.extend([
            f"- **Sample Selection F1:** {sa['mean_selection_f1']}",
            f"- **Sample Unallocated Budget MAE (USD):** ${sa['mean_unallocated_mae_usd']}",
        ])
    if report["schema_errors"]:
        lines.append("")
        lines.append("## Schema Errors")
        for e in report["schema_errors"]:
            lines.append(f"- {e}")

    lines.extend([
        "",
        "## Per-Case Verdicts",
        "",
        "| case_id | Verdict | Allocated (USD) | Unallocated (USD) | Evidence Refs | Reason |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for v in report["verdicts"]:
        verdict_str = "PASS" if v["passed"] else "FAIL"
        reason = "; ".join(v.get("issues", [])) if v.get("issues") else "All schema, budget, guardrail, and evidence checks passed."
        lines.append(
            f"| {v['case_id']} | {verdict_str} | {v.get('allocated_usd', 0):.2f} | "
            f"{v.get('unallocated_usd', 0):.2f} | {v.get('evidence_count', 0)} | {reason} |"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_usage_report_markdown(usage: dict[str, Any], out_path: Path) -> None:
    lines = [
        "# ADPULSE AI — Token Usage & Cost Report",
        "",
        f"- **Active Provider Mode:** `{CONFIG.active_provider}`",
        f"- **Total Requests:** {usage.get('total_requests', 0)}",
        f"- **Total Model Calls:** {usage.get('total_calls', 0)}",
        f"- **Total Input Tokens:** {usage.get('total_input_tokens', 0)}",
        f"- **Total Output Tokens:** {usage.get('total_output_tokens', 0)}",
        f"- **Total Tokens:** {usage.get('total_tokens', 0)}",
        f"- **Average Tokens per Request:** {usage.get('avg_tokens_per_request', 0)}",
        f"- **Estimated Total Cost (USD):** ${usage.get('estimated_total_cost_usd', 0.0):.6f}",
        f"- **Estimated Cost per Request (USD):** ${usage.get('estimated_cost_per_request_usd', 0.0):.6f}",
        "",
        "## Per-Model Breakdown",
        "",
        "| Provider | Model | Calls | Input Tokens | Output Tokens | Total Tokens | Est. Cost (USD) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    models = usage.get("models") or []
    if models:
        for m in models:
            lines.append(
                f"| {m['provider']} | {m['model']} | {m['calls']} | {m['input_tokens']} | "
                f"{m['output_tokens']} | {m['total_tokens']} | ${m['estimated_cost_usd']:.6f} |"
            )
    else:
        lines.append(
            f"| local-fallback | local-evidence-fallback | {usage.get('total_requests', 0)} | 0 | 0 | 0 | $0.000000 |"
        )
        lines.extend([
            "",
            "> **Note:** No external LLM/VLM API key (`GEMINI_API_KEY` / `OPENAI_API_KEY`) was configured in this environment, so the run executed in deterministic local-evidence-fallback mode with 0 paid API tokens.",
        ])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_full_evaluation(
    requests_csv: Path = MARKETING_REQUESTS_CSV,
    output_csv: Path = OUTPUT_CSV,
    sample_expected_csv: Optional[Path] = None,
    usage_summary: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    report = evaluate_csv_against_requests(
        requests_csv=requests_csv,
        output_csv=output_csv,
        sample_expected_csv=sample_expected_csv,
    )
    write_evaluation_markdown(report, EVAL_DIR / "evaluation.md")
    if usage_summary is not None:
        write_usage_report_markdown(usage_summary, EVAL_DIR / "usage_report.md")
    return report
