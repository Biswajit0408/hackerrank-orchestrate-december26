"""Guardrail and eligibility constraint verification engine."""
from __future__ import annotations

from typing import Any, Optional

from agent.schemas import DecisionSpec
from tools.database_tools import get_secondary_reports


def check_secondary_guardrail(
    rate_pct: Optional[float],
    operator: str,
    limit_pct: float,
    status: str,
) -> Optional[bool]:
    """Evaluate secondary metric against limit_pct using dynamic operator."""
    if status != "confirmed" or rate_pct is None:
        return None
    if operator == "<=":
        return rate_pct <= limit_pct
    if operator == ">=":
        return rate_pct >= limit_pct
    raise ValueError(f"Unsupported secondary_operator: {operator}")


def check_zero_live_misroutes(delivery_id: str, as_of: str) -> tuple[bool, Optional[str]]:
    """Verify live_mode_misrouting_rate == 0 for requests requiring zero live-mode misroutes."""
    secs = get_secondary_reports([delivery_id], as_of=as_of)
    live_reps = [
        s for s in secs
        if s["metric"] == "live_mode_misrouting_rate"
        and (s["reported_on"] is None or s["reported_on"] <= as_of)
    ]
    if not live_reps:
        return False, "No live_mode_misrouting_rate report available by as_of."
    # Prefer settled
    settled = [
        s for s in live_reps
        if s.get("numerator") is not None and (not s.get("settles_on") or s["settles_on"] <= as_of)
    ]
    if not settled:
        return False, "live_mode_misrouting_rate report is still pending settlement."
    latest = sorted(settled, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]
    if int(latest["numerator"]) > 0:
        return False, f"live_mode_misrouting_rate has {latest['numerator']} misroute(s) (requires 0)."
    return True, None


def evaluate_candidate_eligibility(
    candidate: dict[str, Any],
    spec: DecisionSpec,
    ad_info: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Evaluate all eligibility, sample-size, creative, and guardrail constraints for one candidate."""
    reasons: list[str] = []
    eligible = True

    if not candidate["scope_eligible"]:
        eligible = False
        reasons.append("Scope is marked ineligible (eligible=0).")

    if ad_info is not None and ad_info.get("ad_source") not in (None, "campaign"):
        eligible = False
        reasons.append(f"Ad source '{ad_info.get('ad_source')}' is a peer/non-campaign reference and cannot receive rollout budget.")

    # Ad-specific limit check
    ad_lim = candidate.get("ad_limit")
    ad_max_spend: Optional[float] = None
    if ad_lim is not None:
        if ad_lim.get("max_spend_usd") is not None:
            ad_max_spend = float(ad_lim["max_spend_usd"])
            if ad_max_spend <= 0.0:
                eligible = False
                reasons.append(f"Ad limit blocks spend ($0): {ad_lim.get('reason', '')}")
        if ad_lim.get("remaining_capacity") is not None and int(ad_lim["remaining_capacity"]) <= 0:
            eligible = False
            reasons.append("Ad remaining capacity is 0.")

    # Scope cap check
    scope_max = candidate.get("scope_max_spend_usd")
    if scope_max is not None and float(scope_max) <= 0.0:
        eligible = False
        reasons.append("Scope max_spend_usd is 0.")

    # Outcome confirmation check
    out_status = candidate["outcome_status"]
    out_cnt = candidate["outcome_count"]
    if out_status != "confirmed" or out_cnt is None:
        eligible = False
        reasons.append(f"Primary outcome is {out_status} as of {spec.as_of}.")
    elif out_cnt <= 0:
        eligible = False
        reasons.append("Confirmed qualifying outcomes is 0.")
    elif spec.min_confirmed_outcomes > 0 and out_cnt < spec.min_confirmed_outcomes:
        eligible = False
        reasons.append(
            f"Confirmed outcomes ({out_cnt}) below minimum threshold ({spec.min_confirmed_outcomes})."
        )

    # Secondary guardrail check
    meets_sec = check_secondary_guardrail(
        candidate["secondary_rate_pct"],
        spec.secondary_operator,
        spec.secondary_limit_pct,
        candidate["secondary_status"],
    )
    if meets_sec is None:
        eligible = False
        reasons.append(f"Secondary metric ({spec.secondary_metric}) is {candidate['secondary_status']}.")
    elif not meets_sec:
        eligible = False
        reasons.append(
            f"Secondary metric {spec.secondary_metric}={candidate['secondary_rate_pct']}% "
            f"violates {spec.secondary_operator} {spec.secondary_limit_pct}%."
        )

    # Extra zero live-mode misroute check if requested
    if spec.requires_zero_live_misroutes:
        ok_live, live_reason = check_zero_live_misroutes(candidate["delivery_id"], spec.as_of)
        if not ok_live:
            eligible = False
            if live_reason:
                reasons.append(live_reason)

    # Unresolved cohort worst-case check (e.g. case_642 / case_643)
    if spec.unresolved_cohort is not None and ad_info is not None:
        uc = spec.unresolved_cohort
        copy_lower = (ad_info.get("ad_copy") or "").lower()
        target_lang = (uc.target_language_or_variant or "").lower()
        if not target_lang or target_lang in copy_lower or target_lang in (candidate.get("language") or "").lower():
            worst_case_pct = ((uc.observed_bad_count + uc.unresolved_count) / uc.cohort_size) * 100.0
            if spec.secondary_operator == "<=" and worst_case_pct > spec.secondary_limit_pct:
                eligible = False
                reasons.append(
                    f"Worst-case unresolved rate {worst_case_pct:.2f}% exceeds {spec.secondary_limit_pct}% limit."
                )

    # Effective spend cap for this candidate
    caps = [spec.budget_usd]
    if scope_max is not None:
        caps.append(float(scope_max))
    if ad_max_spend is not None:
        caps.append(ad_max_spend)
    effective_cap = max(0.0, min(caps)) if eligible else 0.0

    return {
        **candidate,
        "eligible_for_funding": eligible,
        "ineligibility_reasons": reasons,
        "meets_secondary_limit": meets_sec,
        "effective_cap_usd": effective_cap,
    }
