"""Strict UTF-8 LF CSV writer matching the official output contract."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from agent.schemas import CasePlanOutput


OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def _compact_json(items: list[Any]) -> str:
    serialized = [
        item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item
        for item in items
    ]
    return json.dumps(serialized, ensure_ascii=False, separators=(",", ":"))


def _format_number(val: float) -> int | float:
    rounded = round(float(val), 2)
    if abs(rounded - round(rounded)) < 1e-9:
        return int(round(rounded))
    return rounded


def _format_allocations(allocs: list[Any]) -> str:
    out = []
    for a in allocs:
        d = a.model_dump() if hasattr(a, "model_dump") else dict(a)
        d["allocation_usd"] = _format_number(d["allocation_usd"])
        out.append(d)
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _format_decision_metrics(metrics: list[Any]) -> str:
    out = []
    for m in metrics:
        d = m.model_dump() if hasattr(m, "model_dump") else dict(m)
        # Keep secondary.meets_limit even when None (null in JSON)
        # Keep primary.value and secondary.value even when None (null in JSON)
        if d.get("spend_usd") is None:
            d.pop("spend_usd", None)
        if d.get("qualifying_outcomes") is None:
            d.pop("qualifying_outcomes", None)
        out.append(d)
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _format_creative_recs(recs: list[Any]) -> str:
    out = []
    for r in recs:
        d = r.model_dump() if hasattr(r, "model_dump") else dict(r)
        # Preserve ad_variant_id even if null; drop optional None fields like reference/reason if None
        if d.get("reference") is None:
            d.pop("reference", None)
        if d.get("reason") is None:
            d.pop("reason", None)
        out.append(d)
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _format_comparisons(cmps: list[Any]) -> str:
    out = []
    for c in cmps:
        d = c.model_dump() if hasattr(c, "model_dump") else dict(c)
        # Keep comparison_id even when null; remove inapplicable optional fields
        for k in ["finding", "decision_rule", "estimated_cost_usd", "available_for_test_usd", "fits_budget", "fits_deadline"]:
            if d.get(k) is None:
                d.pop(k, None)
        out.append(d)
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _sanitize_rationale(text: str) -> str:
    # Remove newlines and markdown formatting inside CSV cells
    cleaned = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    return cleaned.strip()


def write_output_csv(plans: list[CasePlanOutput], output_path: Path) -> None:
    """Write validated CasePlanOutput records to output_path with UTF-8 and LF line endings."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(OUTPUT_COLUMNS)
        for plan in plans:
            writer.writerow(
                [
                    plan.case_id,
                    _format_allocations(plan.allocations_json),
                    _format_number(plan.unallocated_budget_usd),
                    _format_decision_metrics(plan.decision_metrics_json),
                    _format_creative_recs(plan.creative_recommendations_json),
                    _format_comparisons(plan.comparisons_json),
                    _compact_json(plan.evidence_refs_json),
                    _sanitize_rationale(plan.rationale),
                ]
            )
