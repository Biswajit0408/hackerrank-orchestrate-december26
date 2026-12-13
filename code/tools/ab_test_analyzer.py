"""A/B comparison analyzer for ab_tests.sqlite."""
from __future__ import annotations

from typing import Any

from tools.database_tools import (
    get_ab_tests_for_deliveries,
    get_delivery_by_id,
    get_outcome_reports,
    get_secondary_reports,
)
from tools.performance_analytics import select_best_outcome_report, select_best_secondary_report


def analyze_ab_tests(
    delivery_ids: list[str],
    success_event: str,
    secondary_metric: str,
    secondary_operator: str,
    secondary_limit_pct: float,
    as_of: str,
) -> list[dict[str, Any]]:
    """Retrieve and analyze completed A/B comparisons available by as_of."""
    ab_rows = get_ab_tests_for_deliveries(delivery_ids, as_of=as_of)
    if not ab_rows:
        return []

    by_comp: dict[str, list[dict[str, Any]]] = {}
    for r in ab_rows:
        by_comp.setdefault(r["comparison_id"], []).append(r)

    analyzed: list[dict[str, Any]] = []
    for comp_id, arms in by_comp.items():
        arm_details = []
        all_deliv_ids = [a["delivery_id"] for a in arms]
        out_rows = get_outcome_reports(all_deliv_ids, as_of=as_of)
        sec_rows = get_secondary_reports(all_deliv_ids, as_of=as_of)

        for arm in arms:
            did = arm["delivery_id"]
            deliv = get_delivery_by_id(did, as_of=as_of)
            spend = float(deliv["spend_usd"]) if deliv and deliv.get("spend_usd") is not None else None
            ad_id = deliv["ad_id"] if deliv else None

            d_outs = [o for o in out_rows if o["delivery_id"] == did]
            d_secs = [s for s in sec_rows if s["delivery_id"] == did]
            out_rep = select_best_outcome_report(d_outs, success_event, as_of)
            sec_rep = select_best_secondary_report(d_secs, secondary_metric, as_of)

            out_cnt = (
                int(out_rep["count"])
                if out_rep and out_rep.get("count") is not None and not (out_rep.get("settles_on") and out_rep["settles_on"] > as_of)
                else None
            )
            cpo = round(spend / out_cnt, 2) if (spend is not None and out_cnt and out_cnt > 0) else None

            sec_pct = None
            meets = None
            if sec_rep and sec_rep.get("numerator") is not None and sec_rep.get("denominator"):
                if not sec_rep.get("settles_on") or sec_rep["settles_on"] <= as_of:
                    sec_pct = round((sec_rep["numerator"] / sec_rep["denominator"]) * 100.0, 2)
                    if secondary_operator == "<=":
                        meets = sec_pct <= secondary_limit_pct
                    else:
                        meets = sec_pct >= secondary_limit_pct

            arm_details.append(
                {
                    "arm_id": arm["arm_id"],
                    "delivery_id": did,
                    "ad_id": ad_id,
                    "spend_usd": spend,
                    "outcomes": out_cnt,
                    "cpo_usd": cpo,
                    "secondary_pct": sec_pct,
                    "secondary_num": sec_rep.get("numerator") if sec_rep else None,
                    "secondary_den": sec_rep.get("denominator") if sec_rep else None,
                    "meets_limit": meets,
                    "assignment_method": arm.get("assignment_method"),
                    "changed_element": arm.get("changed_element"),
                    "held_fixed": arm.get("held_fixed"),
                    "reported_on": arm.get("reported_on"),
                }
            )

        analyzed.append(
            {
                "comparison_id": comp_id,
                "arms": arm_details,
                "reported_on": arms[0].get("reported_on"),
            }
        )
    return analyzed
