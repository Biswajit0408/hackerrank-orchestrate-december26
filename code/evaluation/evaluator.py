"""Deterministic & trajectory evaluator for ADPULSE AI outputs."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Optional

from config import TRACES_DIR
from tools.database_tools import get_case_scopes
from utils.csv_writer import OUTPUT_COLUMNS


def evaluate_single_case(
    req_row: dict[str, Any],
    out_row: dict[str, Any],
    trace_data: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run deterministic schema, budget, guardrail, evidence, and trace checks for one case."""
    case_id = req_row["case_id"]
    budget = float(req_row["budget_usd"])
    op = req_row["secondary_operator"]
    limit = float(req_row["secondary_limit_pct"])
    issues: list[str] = []

    # 1. Schema & JSON validity
    for col in ["allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json"]:
        try:
            parsed = json.loads(out_row[col])
            if not isinstance(parsed, list):
                issues.append(f"{col} is not a JSON array.")
        except Exception as exc:
            issues.append(f"{col} invalid JSON: {exc}")
            parsed = []

    allocs = json.loads(out_row["allocations_json"])
    metrics = json.loads(out_row["decision_metrics_json"])
    ev_refs = json.loads(out_row["evidence_refs_json"])

    # 2. Budget reconciliation
    try:
        unalloc = float(out_row["unallocated_budget_usd"])
        alloc_sum = sum(float(a["allocation_usd"]) for a in allocs)
        if alloc_sum < -1e-6 or alloc_sum > budget + 1e-6:
            issues.append(f"Allocated ${alloc_sum} out of [0, {budget}].")
        if abs((alloc_sum + unalloc) - budget) > 1e-2:
            issues.append(f"Budget does not reconcile: {alloc_sum} + {unalloc} != {budget}.")
    except Exception as exc:
        issues.append(f"Budget math error: {exc}")

    # 3. Scope eligibility & secondary guardrail check
    scopes = {s["scope_id"]: s for s in get_case_scopes(case_id)}
    metric_by_key = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in metrics}
    for a in allocs:
        sid = a["scope"]["scope_id"]
        aid = a["ad_variant_id"]
        sc = scopes.get(sid)
        if sc is None or not sc.get("eligible"):
            issues.append(f"Allocated to ineligible or unknown scope {sid}.")
        m = metric_by_key.get((aid, sid))
        if m:
            sec = m.get("secondary", {})
            if sec.get("meets_limit") is False:
                issues.append(f"Allocated to {aid} in {sid} despite failing secondary limit.")

    # 4. Evidence quality
    if not ev_refs:
        issues.append("evidence_refs_json is empty.")
    if not (out_row.get("rationale") or "").strip():
        issues.append("rationale is empty.")

    # 5. Trace check
    trace_ok = True
    if trace_data is not None:
        agents_seen = {e.get("agent") for e in trace_data.get("events", [])}
        if "StrategyAgent" not in agents_seen or "DataIntelligenceAgent" not in agents_seen:
            trace_ok = False
            issues.append("Incomplete agent trace.")

    return {
        "case_id": case_id,
        "passed": len(issues) == 0,
        "issues": issues,
        "allocated_usd": sum(float(a["allocation_usd"]) for a in allocs),
        "unallocated_usd": float(out_row["unallocated_budget_usd"]),
        "evidence_count": len(ev_refs),
        "trace_ok": trace_ok,
    }


def evaluate_csv_against_requests(
    requests_csv: Path,
    output_csv: Path,
    sample_expected_csv: Optional[Path] = None,
    traces_dir: Path = TRACES_DIR,
) -> dict[str, Any]:
    """Evaluate every row of output_csv against requests_csv (and optional expected sample)."""
    with open(requests_csv, encoding="utf-8") as f:
        reqs = list(csv.DictReader(f))
    with open(output_csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        out_cols = reader.fieldnames
        outs = list(reader)

    schema_errors: list[str] = []
    if out_cols != OUTPUT_COLUMNS:
        schema_errors.append(f"Column mismatch: {out_cols} != {OUTPUT_COLUMNS}")

    req_ids = [r["case_id"] for r in reqs]
    out_ids = [o["case_id"] for o in outs]
    if len(out_ids) != len(req_ids):
        schema_errors.append(f"Row count mismatch: {len(out_ids)} != {len(req_ids)}")
    if len(set(out_ids)) != len(out_ids):
        schema_errors.append("Duplicate case_ids in output.csv")
    if set(req_ids) != set(out_ids):
        schema_errors.append("case_id set mismatch between requests and output.csv")

    out_by_id = {o["case_id"]: o for o in outs}
    verdicts: list[dict[str, Any]] = []
    for r in reqs:
        cid = r["case_id"]
        o = out_by_id.get(cid)
        if o is None:
            verdicts.append({"case_id": cid, "passed": False, "issues": ["Missing from output.csv"]})
            continue
        t_path = traces_dir / f"{cid}.json"
        trace_data = json.loads(t_path.read_text(encoding="utf-8")) if t_path.exists() else None
        verdicts.append(evaluate_single_case(r, o, trace_data))

    # Optional sample validation alignment
    sample_metrics = None
    if sample_expected_csv and sample_expected_csv.exists():
        with open(sample_expected_csv, encoding="utf-8") as f:
            exp_by_id = {r["case_id"]: r for r in csv.DictReader(f)}
        f1_scores = []
        alloc_maes = []
        for cid, exp in exp_by_id.items():
            pred = out_by_id.get(cid)
            if not pred:
                continue
            exp_set = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in json.loads(exp["allocations_json"])}
            pred_set = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in json.loads(pred["allocations_json"])}
            if not exp_set and not pred_set:
                f1 = 1.0
            elif not exp_set or not pred_set:
                f1 = 0.0
            else:
                tp = len(exp_set & pred_set)
                prec = tp / len(pred_set)
                rec = tp / len(exp_set)
                f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            f1_scores.append(f1)

            exp_unalloc = float(exp["unallocated_budget_usd"])
            pred_unalloc = float(pred["unallocated_budget_usd"])
            alloc_maes.append(abs(exp_unalloc - pred_unalloc))

        sample_metrics = {
            "count": len(f1_scores),
            "mean_selection_f1": round(sum(f1_scores) / max(1, len(f1_scores)), 4),
            "mean_unallocated_mae_usd": round(sum(alloc_maes) / max(1, len(alloc_maes)), 2),
        }

    passed_count = sum(1 for v in verdicts if v["passed"])
    return {
        "total_cases": len(reqs),
        "passed_cases": passed_count,
        "failed_cases": len(reqs) - passed_count,
        "schema_errors": schema_errors,
        "sample_alignment": sample_metrics,
        "verdicts": verdicts,
    }
