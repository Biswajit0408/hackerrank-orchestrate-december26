"""Budget Optimizer & Rationale Synthesizer Agent."""
from __future__ import annotations

from typing import Any, Optional

from agent.schemas import (
    AllocationRecord,
    DecisionMetricRecord,
    DecisionSpec,
    MetricDetail,
    ScopeRef,
    SecondaryMetricDetail,
)
from config import CONFIG
from tools.budget_optimizer import compute_net_value_for_allocation, optimize_budget
from tools.constraint_engine import evaluate_candidate_eligibility
from utils.logger import TraceLogger


def _build_decision_metrics(
    evaluated_candidates: list[dict[str, Any]],
    spec: DecisionSpec,
    allocations: list[AllocationRecord],
) -> list[DecisionMetricRecord]:
    alloc_map = {(a.ad_variant_id, a.scope.scope_id): a.allocation_usd for a in allocations}
    records: list[DecisionMetricRecord] = []

    for c in evaluated_candidates:
        key = (c["ad_id"], c["scope_id"])
        alloc_usd = alloc_map.get(key)

        if spec.objective == "cost_per_outcome":
            prim_val = c["cost_per_outcome"]
            prim_unit = "USD"
            prim_status = "confirmed" if (c["outcome_status"] == "confirmed" and prim_val is not None) else (
                "pending" if c["outcome_status"] == "pending" else "unavailable"
            )
        elif spec.objective == "max_confirmed_outcomes":
            prim_val = float(c["outcome_count"]) if c["outcome_count"] is not None else None
            prim_unit = "count"
            prim_status = c["outcome_status"]
        else:  # net_value
            prim_unit = "USD"
            if c["outcome_status"] == "confirmed" and c["outcome_count"] is not None and c["spend_usd"] > 0:
                ref_alloc = alloc_usd if alloc_usd is not None else min(spec.budget_usd, c["effective_cap_usd"] or spec.budget_usd)
                val = (
                    spec.signed_contributions[c["ad_id"]].value_usd
                    if c["ad_id"] in spec.signed_contributions
                    else float(spec.outcome_value_usd or 0.0)
                )
                inc = float(spec.incentive_cost_usd or 0.0)
                _, nv = compute_net_value_for_allocation(ref_alloc, c["outcome_count"], c["spend_usd"], val, inc)
                prim_val = nv
                prim_status = "projected" if alloc_usd is not None else "confirmed"
            else:
                prim_val = None
                prim_status = c["outcome_status"]

        sec_status = c["secondary_status"]
        sec_val = c["secondary_rate_pct"] if sec_status == "confirmed" else None

        records.append(
            DecisionMetricRecord(
                ad_variant_id=c["ad_id"],
                scope=ScopeRef(scope_id=c["scope_id"]),
                spend_usd=round(c["spend_usd"], 2),
                qualifying_outcomes=c["outcome_count"],
                primary=MetricDetail(
                    name=spec.objective,
                    value=prim_val,
                    unit=prim_unit,
                    status=prim_status,
                ),
                secondary=SecondaryMetricDetail(
                    name=spec.secondary_metric,
                    value=sec_val,
                    unit="percent",
                    status=sec_status,
                    operator=spec.secondary_operator,
                    limit=spec.secondary_limit_pct,
                    meets_limit=c["meets_secondary_limit"],
                ),
            )
        )
    return records


def _synthesize_rationale(
    spec: DecisionSpec,
    evaluated_candidates: list[dict[str, Any]],
    allocations: list[AllocationRecord],
    unallocated: float,
    opt_meta: dict[str, Any],
    trace_logger: Optional[TraceLogger] = None,
) -> str:
    """Produce a concise, evidence-grounded rationale with counterfactual trigger."""
    # Local evidence-grounded synthesis
    parts: list[str] = []
    if allocations:
        funded_strs = []
        cand_by_key = {(c["ad_id"], c["scope_id"]): c for c in evaluated_candidates}
        for a in allocations:
            c = cand_by_key.get((a.ad_variant_id, a.scope.scope_id), {})
            reg = c.get("region") or a.scope.scope_id
            cpo = c.get("cost_per_outcome")
            sec_r = c.get("secondary_rate_pct")
            metric_bit = f" (${cpo:.2f}/outcome, {spec.secondary_metric}={sec_r}%)" if (cpo is not None and sec_r is not None) else ""
            funded_strs.append(f"Fund {a.ad_variant_id} in {reg} ({a.scope.scope_id}) for ${a.allocation_usd:.0f}{metric_bit}")
        parts.append("; ".join(funded_strs) + ".")
    else:
        reason = opt_meta.get("reason") or "no option met all eligibility, sample, and guardrail requirements"
        parts.append(f"Allocate $0 and leave ${unallocated:.0f} unallocated because {reason.lower()}.")

    if unallocated > 0 and allocations:
        parts.append(f"Leave ${unallocated:.0f} unallocated due to scope/ad caps or pending/ineligible options.")

    excluded = [c for c in evaluated_candidates if not c["eligible_for_funding"]]
    if excluded:
        ex = excluded[0]
        why = ex["ineligibility_reasons"][0] if ex["ineligibility_reasons"] else "failed constraints"
        parts.append(f"Excluded {ex['ad_id']} ({ex.get('region', ex['scope_id'])}): {why}")

    parts.append(
        f"Decision would change if pending cohorts settle with {spec.secondary_metric} "
        f"{spec.secondary_operator} {spec.secondary_limit_pct}% and stronger {spec.objective} than current funded options."
    )
    fallback_text = " ".join(parts)

    if CONFIG.has_llm_api and CONFIG.gemini_api_key:
        try:
            from google import genai
            client = genai.Client(api_key=CONFIG.gemini_api_key)
            prompt = (
                f"Write a concise 2-3 sentence plain-text rationale (no markdown) for {spec.case_id} ({spec.objective}). "
                f"Draft facts: {fallback_text}"
            )
            resp = client.models.generate_content(model=CONFIG.strategy_model, contents=prompt)
            usage = getattr(resp, "usage_metadata", None)
            if trace_logger and usage:
                trace_logger.record_model_call(
                    "google-genai",
                    CONFIG.strategy_model,
                    getattr(usage, "prompt_token_count", 0) or 0,
                    getattr(usage, "candidates_token_count", 0) or 0,
                )
            txt = (resp.text or "").strip()
            if txt:
                return txt
        except Exception:
            pass

    return fallback_text


def run_budget_optimization(
    spec: DecisionSpec,
    data_bundle: dict[str, Any],
    trace_logger: Optional[TraceLogger] = None,
) -> dict[str, Any]:
    """Evaluate all candidates, optimize budget, build decision_metrics, and synthesize rationale."""
    ad_map = data_bundle["ads"]
    evaluated = [
        evaluate_candidate_eligibility(d, spec, ad_map.get(d["ad_id"]))
        for d in data_bundle["deliveries"]
    ]
    allocations, unallocated, opt_meta = optimize_budget(evaluated, spec)
    decision_metrics = _build_decision_metrics(evaluated, spec, allocations)
    rationale = _synthesize_rationale(spec, evaluated, allocations, unallocated, opt_meta, trace_logger)

    return {
        "evaluated_candidates": evaluated,
        "allocations": allocations,
        "unallocated_budget_usd": unallocated,
        "decision_metrics": decision_metrics,
        "rationale": rationale,
        "opt_meta": opt_meta,
    }
