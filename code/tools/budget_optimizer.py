"""Objective-specific budget optimization engine."""
from __future__ import annotations

import math
from typing import Any, Optional

from agent.schemas import AllocationRecord, DecisionSpec, ScopeRef


def compute_net_value_for_allocation(
    allocation_usd: float,
    historical_outcomes: int,
    historical_spend: float,
    outcome_value_usd: float,
    incentive_cost_usd: float,
) -> tuple[int, float]:
    """Exact Net Value formula: floor(alloc * hist_out / hist_spend) * (val - inc) - alloc."""
    if historical_spend <= 0 or allocation_usd <= 0:
        return 0, 0.0
    projected = math.floor(allocation_usd * historical_outcomes / historical_spend)
    net_val = projected * (outcome_value_usd - incentive_cost_usd) - allocation_usd
    return projected, round(net_val, 2)


def _get_unit_contribution(ad_id: str, spec: DecisionSpec) -> tuple[float, float]:
    """Return (outcome_value_usd, incentive_cost_usd) respecting signed contribution terms."""
    if ad_id in spec.signed_contributions:
        term = spec.signed_contributions[ad_id]
        if term.effective_on is None or term.effective_on <= spec.as_of:
            return term.value_usd, float(spec.incentive_cost_usd or 0.0)
    val = float(spec.outcome_value_usd or 0.0)
    inc = float(spec.incentive_cost_usd or 0.0)
    return val, inc


def _optimize_fixed_blocks(
    candidates: list[dict[str, Any]],
    spec: DecisionSpec,
) -> tuple[list[AllocationRecord], dict[str, Any]]:
    """Optimize discrete fixed booking options / bundles (e.g., case_293, case_442, case_54)."""
    # Build lookup by (ad_id, region_lower)
    by_ad_region: dict[tuple[str, str], dict[str, Any]] = {}
    by_ad: dict[str, dict[str, Any]] = {}
    for c in candidates:
        reg = (c.get("region") or "").lower()
        by_ad_region[(c["ad_id"], reg)] = c
        if c["ad_id"] not in by_ad:
            by_ad[c["ad_id"]] = c

    best_allocs: list[AllocationRecord] = []
    best_outcomes = -1
    best_spend = 0.0
    best_label = None

    for opt in spec.fixed_booking_options:
        if opt.is_bundle and opt.bundle_legs:
            total_cost = sum(float(leg["spend_usd"]) for leg in opt.bundle_legs)
            if total_cost > spec.budget_usd + 1e-9:
                continue
            legs_ok = True
            total_out = 0
            total_num = 0
            total_den = 0
            leg_allocs: list[AllocationRecord] = []
            for leg in opt.bundle_legs:
                ad_id = leg["ad_id"]
                mkt = (leg.get("market") or "").lower()
                cand = by_ad_region.get((ad_id, mkt)) or by_ad.get(ad_id)
                if not cand or not cand["scope_eligible"]:
                    legs_ok = False
                    break
                # Check scope/ad caps
                cap = cand["effective_cap_usd"]
                if not cand["eligible_for_funding"]:
                    # Check if only scope/ad cap matters for explicit fixed bundle
                    scope_cap = cand.get("scope_max_spend_usd")
                    ad_lim = cand.get("ad_limit")
                    ad_cap = float(ad_lim["max_spend_usd"]) if ad_lim and ad_lim.get("max_spend_usd") is not None else spec.budget_usd
                    eff_cap = min(spec.budget_usd, float(scope_cap) if scope_cap is not None else spec.budget_usd, ad_cap)
                    if float(leg["spend_usd"]) > eff_cap + 1e-9:
                        legs_ok = False
                        break
                elif float(leg["spend_usd"]) > cap + 1e-9:
                    legs_ok = False
                    break

                # Per-market secondary cap if specified
                leg_num = leg.get("expected_secondary_num") or 0
                leg_den = leg.get("expected_denominator") or 0
                if spec.per_market_secondary_cap_pct is not None and leg_den > 0:
                    mkt_rate = (leg_num / leg_den) * 100.0
                    if mkt_rate > spec.per_market_secondary_cap_pct:
                        legs_ok = False
                        break
                total_out += int(leg.get("expected_outcomes") or 0)
                total_num += int(leg_num)
                total_den += int(leg_den)
                leg_allocs.append(
                    AllocationRecord(
                        ad_variant_id=ad_id,
                        scope=ScopeRef(scope_id=cand["scope_id"]),
                        allocation_usd=float(leg["spend_usd"]),
                    )
                )
            if not legs_ok:
                continue
            if total_den > 0:
                comb_rate = (total_num / total_den) * 100.0
                if spec.secondary_operator == "<=" and comb_rate > spec.secondary_limit_pct:
                    continue
                if spec.secondary_operator == ">=" and comb_rate < spec.secondary_limit_pct:
                    continue
            if total_out > best_outcomes:
                best_outcomes = total_out
                best_allocs = leg_allocs
                best_spend = total_cost
                best_label = opt.label
        else:
            # Single fixed block option
            cand = by_ad_region.get((opt.ad_id, (opt.market or "").lower())) or by_ad.get(opt.ad_id)
            if not cand or not cand["eligible_for_funding"]:
                continue
            if opt.spend_usd > spec.budget_usd + 1e-9 or opt.spend_usd > cand["effective_cap_usd"] + 1e-9:
                continue
            if opt.expected_outcomes is not None:
                proj_out = opt.expected_outcomes
                if opt.expected_denominator and opt.expected_secondary_num is not None:
                    rate = (opt.expected_secondary_num / opt.expected_denominator) * 100.0
                    if spec.secondary_operator == "<=" and rate > spec.secondary_limit_pct:
                        continue
            else:
                hist_spend = cand["spend_usd"]
                hist_out = cand["outcome_count"] or 0
                proj_out = math.floor((opt.spend_usd / hist_spend) * hist_out) if hist_spend > 0 else 0

            if proj_out > best_outcomes:
                best_outcomes = proj_out
                best_allocs = [
                    AllocationRecord(
                        ad_variant_id=cand["ad_id"],
                        scope=ScopeRef(scope_id=cand["scope_id"]),
                        allocation_usd=float(opt.spend_usd),
                    )
                ]
                best_spend = float(opt.spend_usd)
                best_label = opt.label

    return best_allocs, {
        "mode": "fixed_blocks",
        "selected_option": best_label,
        "projected_outcomes": max(0, best_outcomes),
        "allocated_usd": best_spend,
    }


def optimize_budget(
    candidates: list[dict[str, Any]],
    spec: DecisionSpec,
) -> tuple[list[AllocationRecord], float, dict[str, Any]]:
    """Compute optimal budget allocations and unallocated reserve for the request."""
    if spec.fixed_booking_options:
        allocs, meta = _optimize_fixed_blocks(candidates, spec)
        allocated = round(sum(a.allocation_usd for a in allocs), 2)
        unallocated = round(max(0.0, spec.budget_usd - allocated), 2)
        return allocs, unallocated, meta

    eligible = [c for c in candidates if c["eligible_for_funding"] and c["effective_cap_usd"] > 0]
    if not eligible:
        return [], round(spec.budget_usd, 2), {"mode": spec.objective, "reason": "No eligible guardrail-passing options."}

    # Full-budget net_value alternatives (pick at most one)
    if spec.objective == "net_value" and spec.full_budget_alternatives:
        best_cand = None
        best_nv = 0.0
        best_proj = 0
        for c in eligible:
            alloc_amt = min(spec.budget_usd, c["effective_cap_usd"])
            val, inc = _get_unit_contribution(c["ad_id"], spec)
            proj, nv = compute_net_value_for_allocation(
                alloc_amt, c["outcome_count"], c["spend_usd"], val, inc
            )
            if nv > best_nv:
                best_nv = nv
                best_cand = (c, alloc_amt)
                best_proj = proj
        if best_cand is None or best_nv <= 0:
            return [], round(spec.budget_usd, 2), {
                "mode": "net_value_full_budget",
                "reason": "All eligible options have non-positive net value.",
            }
        c, alloc_amt = best_cand
        allocs = [
            AllocationRecord(
                ad_variant_id=c["ad_id"],
                scope=ScopeRef(scope_id=c["scope_id"]),
                allocation_usd=round(alloc_amt, 2),
            )
        ]
        unallocated = round(max(0.0, spec.budget_usd - alloc_amt), 2)
        return allocs, unallocated, {
            "mode": "net_value_full_budget",
            "projected_outcomes": best_proj,
            "projected_net_value_usd": best_nv,
        }

    # Standard ranking by objective
    if spec.objective == "cost_per_outcome":
        ranked = sorted(
            eligible,
            key=lambda c: (
                c["cost_per_outcome"] if c["cost_per_outcome"] is not None else float("inf"),
                -(c["outcome_count"] or 0),
                c["ad_id"],
                c["scope_id"],
            ),
        )
    elif spec.objective == "max_confirmed_outcomes":
        ranked = sorted(
            eligible,
            key=lambda c: (
                -(c["outcome_count"] / c["spend_usd"]) if c["spend_usd"] > 0 else 0.0,
                -(c["outcome_count"] or 0),
                c["ad_id"],
                c["scope_id"],
            ),
        )
    else:  # net_value
        def _nv_rate(c: dict[str, Any]) -> float:
            val, inc = _get_unit_contribution(c["ad_id"], spec)
            _, nv = compute_net_value_for_allocation(
                min(spec.budget_usd, c["effective_cap_usd"]),
                c["outcome_count"],
                c["spend_usd"],
                val,
                inc,
            )
            return nv

        positive = [c for c in eligible if _nv_rate(c) > 0]
        if not positive:
            return [], round(spec.budget_usd, 2), {
                "mode": "net_value",
                "reason": "All eligible options have non-positive net value.",
            }
        ranked = sorted(positive, key=lambda c: (-_nv_rate(c), c["ad_id"], c["scope_id"]))

    # Greedy allocation respecting scope caps, ad caps, shared caps, and rollout test reserves
    remaining_budget = float(spec.budget_usd)
    shared_cap_remaining: Optional[float] = None
    shared_ads: set[str] = set()
    if spec.shared_cap is not None:
        if spec.shared_cap.effective_on is None or spec.shared_cap.effective_on <= spec.as_of:
            shared_cap_remaining = float(spec.shared_cap.cap_usd)
            shared_ads = set(spec.shared_cap.ad_ids)

    # Track per-(scope_id) remaining cap so two ads in the same scope don't exceed scope_max_spend_usd
    scope_cap_remaining: dict[str, float] = {}
    for c in ranked:
        sid = c["scope_id"]
        if sid not in scope_cap_remaining:
            s_max = c.get("scope_max_spend_usd")
            scope_cap_remaining[sid] = float(s_max) if s_max is not None else spec.budget_usd

    allocations: list[AllocationRecord] = []
    for c in ranked:
        if remaining_budget <= 1e-9:
            break
        sid = c["scope_id"]
        ad_id = c["ad_id"]
        # If rollout_markets is explicitly specified (e.g. rollout+test cases), only fund those in rollout
        if spec.rollout_markets:
            reg_lower = (c.get("region") or "").lower()
            if not any(m.lower() in reg_lower for m in spec.rollout_markets):
                continue

        avail = min(remaining_budget, c["effective_cap_usd"], scope_cap_remaining.get(sid, spec.budget_usd))
        if ad_id in shared_ads and shared_cap_remaining is not None:
            avail = min(avail, shared_cap_remaining)
        avail = round(max(0.0, avail), 2)
        if avail <= 0.0:
            continue

        # Verify net_value > 0 for this exact allocation if objective == net_value
        if spec.objective == "net_value":
            val, inc = _get_unit_contribution(ad_id, spec)
            _, nv = compute_net_value_for_allocation(avail, c["outcome_count"], c["spend_usd"], val, inc)
            if nv <= 0:
                continue

        allocations.append(
            AllocationRecord(
                ad_variant_id=ad_id,
                scope=ScopeRef(scope_id=sid),
                allocation_usd=avail,
            )
        )
        remaining_budget = round(remaining_budget - avail, 2)
        scope_cap_remaining[sid] = round(scope_cap_remaining[sid] - avail, 2)
        if ad_id in shared_ads and shared_cap_remaining is not None:
            shared_cap_remaining = round(shared_cap_remaining - avail, 2)

    allocated_total = round(sum(a.allocation_usd for a in allocations), 2)
    unallocated = round(max(0.0, spec.budget_usd - allocated_total), 2)
    return allocations, unallocated, {"mode": spec.objective, "allocated_usd": allocated_total}
