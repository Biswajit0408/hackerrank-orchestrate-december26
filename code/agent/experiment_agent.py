"""Performance Scientist Agent: Completed A/B test analysis and future experiment design."""
from __future__ import annotations

from typing import Any

from agent.schemas import ComparisonRecord, DecisionSpec
from tools.ab_test_analyzer import analyze_ab_tests
from tools.evidence_ledger import EvidenceLedger


def run_experiment_analysis(
    spec: DecisionSpec,
    data_bundle: dict[str, Any],
    ledger: EvidenceLedger,
    unallocated_after_rollout: float,
) -> list[ComparisonRecord]:
    """Analyze completed A/B tests and propose follow-up experiments when warranted."""
    deliveries = data_bundle["deliveries"]
    delivery_ids = [d["delivery_id"] for d in deliveries]
    completed_tests = analyze_ab_tests(
        delivery_ids=delivery_ids,
        success_event=spec.success_event,
        secondary_metric=spec.secondary_metric,
        secondary_operator=spec.secondary_operator,
        secondary_limit_pct=spec.secondary_limit_pct,
        as_of=spec.as_of,
    )

    comparisons: list[ComparisonRecord] = []
    for t in completed_tests:
        arms = t["arms"]
        arm_ids = [a["arm_id"] for a in arms]
        summaries = []
        for a in arms:
            cpo_s = f"${a['cpo_usd']:.2f}/outcome" if a["cpo_usd"] is not None else "CPO unavailable"
            out_s = f"{a['outcomes']} outcomes" if a["outcomes"] is not None else "pending outcomes"
            sec_s = (
                f"{spec.secondary_metric}={a['secondary_pct']}% ({'PASS' if a['meets_limit'] else 'FAIL'})"
                if a["secondary_pct"] is not None
                else f"{spec.secondary_metric} pending"
            )
            summaries.append(f"{a['arm_id']} ({a['ad_id']}, {a['delivery_id']}): {out_s}, {cpo_s}, {sec_s}")
            ledger.add(
                source_id=t["comparison_id"],
                source_type="ab_test",
                delivery_id=a["delivery_id"],
                detail=f"Completed A/B {t['comparison_id']} arm {a['arm_id']} ({a['ad_id']}): {out_s}, {cpo_s}, {sec_s}.",
            )

        varied_txt = (arms[1].get("changed_element") or "creative variant") if len(arms) > 1 else "creative variant"
        fixed_txt = (arms[0].get("held_fixed") or "audience, placement, offer, spend") if arms else "audience, placement, offer"
        comparisons.append(
            ComparisonRecord(
                status="analyzed",
                comparison_id=t["comparison_id"],
                arms=arm_ids,
                varied=[varied_txt[:180]],
                held_fixed=[fixed_txt[:180]],
                finding=" | ".join(summaries),
            )
        )

    # Check if a proposed A/B test is requested or warranted
    need_proposed = (
        spec.is_rollout_plus_test_question
        or spec.is_creative_placement_ab_question
        or spec.test_budget_spec is not None
        or "propose" in spec.question.lower()
        or "test" in spec.question.lower()
    )

    # Special rule: disappointing launch zero-settled check
    if spec.is_disappointing_launch_question and spec.recommend_test_only_if_zero_settled_for:
        target_ad = spec.recommend_test_only_if_zero_settled_for
        target_delivs = [d for d in deliveries if d["ad_id"] == target_ad]
        has_zero_settled = any(
            d["outcome_status"] == "confirmed" and (d["outcome_count"] or 0) == 0
            for d in target_delivs
        )
        need_proposed = has_zero_settled

    if need_proposed:
        tb = spec.test_budget_spec
        est_cost = tb.total_estimated_cost_usd if (tb and tb.total_estimated_cost_usd is not None) else None
        fits_budget = (unallocated_after_rollout >= est_cost) if est_cost is not None else None
        fits_deadline = None
        if tb and tb.result_deadline:
            # Estimate whether delivery + reporting window can settle by result_deadline
            sec_windows = [
                int(d["secondary_report"]["window_days"])
                for d in deliveries
                if d.get("secondary_report") and d["secondary_report"].get("window_days") is not None
            ]
            max_win = max(sec_windows) if sec_windows else 7
            # Conservative check against as_of + window_days vs decision_deadline/result_deadline
            from datetime import date, timedelta
            try:
                as_of_dt = date.fromisoformat(spec.as_of)
                min_settle = as_of_dt + timedelta(days=max_win + 1)
                if spec.decision_deadline:
                    dl_dt = date.fromisoformat(spec.decision_deadline)
                    fits_deadline = min_settle <= dl_dt
                else:
                    fits_deadline = False
            except Exception:
                fits_deadline = None

        varied_item = tb.draft_question if (tb and tb.draft_question) else "single isolated creative element"
        langs = sorted({d.get("language") for d in deliveries if d.get("language")})
        held_fixed_list = ["audience", "placement", "offer", "CTA", "destination"]
        if langs:
            held_fixed_list.append(f"audience_language ({', '.join(langs)})")
        comparisons.append(
            ComparisonRecord(
                status="proposed",
                comparison_id=None,
                arms=["current rollout creative", "proposed single-edit variant"],
                varied=[varied_item],
                held_fixed=held_fixed_list,
                decision_rule=(
                    f"Switch if the variant improves {spec.objective} over control while keeping "
                    f"{spec.secondary_metric} {spec.secondary_operator} {spec.secondary_limit_pct}% after both arms settle."
                ),
                estimated_cost_usd=est_cost,
                available_for_test_usd=round(unallocated_after_rollout, 2) if est_cost is not None else None,
                fits_budget=fits_budget,
                fits_deadline=fits_deadline,
            )
        )

    return comparisons
