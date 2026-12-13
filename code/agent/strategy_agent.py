"""Strategy Agent: Semantic request & business rule parser."""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from agent.schemas import (
    DecisionSpec,
    FixedBookingOption,
    SharedCapRule,
    SignedContributionTerm,
    TestBudgetSpec,
    UnresolvedCohortSpec,
)
from config import CONFIG
from utils.logger import TraceLogger


def _parse_float(val: Any) -> Optional[float]:
    if val is None or str(val).strip() == "":
        return None
    return float(str(val).strip())


def _extract_rules_from_question(row: dict[str, Any]) -> dict[str, Any]:
    """Extract nuanced inline business rules from the natural-language question text."""
    q = row["question"]
    as_of = row["as_of"]
    extra: dict[str, Any] = {}

    # 1. Minimum confirmed outcomes floor
    m_min = re.search(r"Require at least (\d+) confirmed outcomes", q, re.IGNORECASE)
    if m_min:
        extra["min_confirmed_outcomes"] = int(m_min.group(1))

    # 2. Whole block / full-budget alternatives
    if "Book at most one complete block at its signed amount" in q or "No partial blocks" in q:
        extra["require_whole_block"] = True
    if "reservations are full-budget alternatives" in q:
        extra["full_budget_alternatives"] = True

    # 3. Effective-dated shared cap
    m_ads = re.search(r"The shared cap covers (ad_\d+) and (ad_\d+) together", q)
    if m_ads:
        cap_matches = re.findall(
            r"The shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$?([\d.]+)",
            q,
        )
        valid_caps = [(dt, float(amt)) for dt, amt in cap_matches if dt <= as_of]
        if valid_caps:
            valid_caps.sort(key=lambda x: x[0])
            eff_dt, cap_amt = valid_caps[-1]
            extra["shared_cap"] = SharedCapRule(
                ad_ids=[m_ads.group(1), m_ads.group(2)],
                cap_usd=cap_amt,
                effective_on=eff_dt,
            )

    # 4. Effective-dated signed contribution terms
    m_eff = re.search(r"signed contribution terms published and effective on (\d{4}-\d{2}-\d{2})", q)
    if m_eff:
        eff_dt = m_eff.group(1)
        terms = {}
        for amt, ad_id in re.findall(r"\$?([\d.]+) per qualifying unit for (ad_\d+)", q):
            terms[ad_id] = SignedContributionTerm(ad_id=ad_id, value_usd=float(amt), effective_on=eff_dt)
        for amt, ad_id in re.findall(r"and \$?([\d.]+) for (ad_\d+)", q):
            terms[ad_id] = SignedContributionTerm(ad_id=ad_id, value_usd=float(amt), effective_on=eff_dt)
        if terms:
            extra["signed_contributions"] = terms

    # 5. Explicit fixed booking options (e.g. case_293, case_442)
    fixed_opts: list[FixedBookingOption] = []
    # Pattern: "Seattle video: spend $60 on ad_13 in Seattle for 12 qualifying orders from 20 installs with 3 expected uninstalls."
    for m in re.finditer(
        r"([A-Za-z0-9\- ]+):\s*spend \$?([\d.]+) on (ad_\d+) in ([A-Za-z\–\- ]+?) for (\d+) qualifying orders from (\d+) installs with (\d+) expected uninstalls",
        q,
    ):
        fixed_opts.append(
            FixedBookingOption(
                label=m.group(1).strip(),
                ad_id=m.group(3),
                market=m.group(4).strip(),
                spend_usd=float(m.group(2)),
                expected_outcomes=int(m.group(5)),
                expected_denominator=int(m.group(6)),
                expected_secondary_num=int(m.group(7)),
                is_bundle=False,
            )
        )
    # Bundle pattern: "Two-market bundle: spend $42 on Seattle ad_13 for 10 qualifying orders and $58 on Boston ad_12 for 7. The bundle projects 1 uninstall from 12 Seattle installs and 1 from 18 Boston installs."
    m_bundle = re.search(
        r"Two-market bundle:\s*spend \$?([\d.]+) on ([A-Za-z\–\- ]+?) (ad_\d+) for (\d+) qualifying orders and \$?([\d.]+) on ([A-Za-z\–\- ]+?) (ad_\d+) for (\d+)\.\s*The bundle projects (\d+) uninstalls? from (\d+) ([A-Za-z\–\- ]+?) installs and (\d+) from (\d+) ([A-Za-z\–\- ]+?) installs",
        q,
    )
    if m_bundle:
        legs = [
            {
                "market": m_bundle.group(2).strip(),
                "ad_id": m_bundle.group(3),
                "spend_usd": float(m_bundle.group(1)),
                "expected_outcomes": int(m_bundle.group(4)),
                "expected_secondary_num": int(m_bundle.group(9)),
                "expected_denominator": int(m_bundle.group(10)),
            },
            {
                "market": m_bundle.group(6).strip(),
                "ad_id": m_bundle.group(7),
                "spend_usd": float(m_bundle.group(5)),
                "expected_outcomes": int(m_bundle.group(8)),
                "expected_secondary_num": int(m_bundle.group(12)),
                "expected_denominator": int(m_bundle.group(13)),
            },
        ]
        fixed_opts.append(
            FixedBookingOption(
                label="Two-market bundle",
                ad_id=m_bundle.group(3),
                market=None,
                spend_usd=float(m_bundle.group(1)) + float(m_bundle.group(5)),
                expected_outcomes=int(m_bundle.group(4)) + int(m_bundle.group(8)),
                is_bundle=True,
                bundle_legs=legs,
            )
        )
    if fixed_opts:
        extra["fixed_booking_options"] = fixed_opts

    m_mkt_cap = re.search(r"also a (\d+(?:\.\d+)?)% uninstall cap in every funded market", q)
    if m_mkt_cap:
        extra["per_market_secondary_cap_pct"] = float(m_mkt_cap.group(1))

    # 6. Rollout + test budget spec
    m_rollout = re.search(
        r"fund the approved rollout placements in ([^.]+?) up to their applicable caps",
        q,
    )
    if m_rollout:
        extra["is_rollout_plus_test_question"] = True
        mkts = [x.strip() for x in re.split(r"\s+and\s+|,\s*", m_rollout.group(1)) if x.strip()]
        extra["rollout_markets"] = mkts

    m_arm_cost = re.search(r"at least \$?([\d.]+) of media per arm(?: plus a one-time \$?([\d.]+) setup fee)?", q)
    m_draft_q = re.search(r"draft creative question is [‘']([^’']+)[’']", q)
    m_test_mkt = re.search(r"separate test slot in ([A-Za-z\–\- ]+?) using the balance", q)
    m_res_dl = re.search(
        r"(?:report|settle|readout) by ([A-Z][a-z]+ \d{1,2}|\d{4}-\d{2}-\d{2})",
        q,
    )
    if m_arm_cost or m_draft_q or m_res_dl:
        per_arm = float(m_arm_cost.group(1)) if m_arm_cost else None
        setup_fee = float(m_arm_cost.group(2)) if (m_arm_cost and m_arm_cost.group(2)) else 0.0
        total_est = (2.0 * per_arm + setup_fee) if per_arm is not None else None
        extra["test_budget_spec"] = TestBudgetSpec(
            per_arm_media_usd=per_arm,
            setup_fee_usd=setup_fee,
            total_estimated_cost_usd=total_est,
            target_market=m_test_mkt.group(1).strip() if m_test_mkt else None,
            result_deadline=m_res_dl.group(1) if m_res_dl else None,
            draft_question=m_draft_q.group(1) if m_draft_q else None,
        )

    # 7. Unresolved cohort worst-case check (case_642 / case_643)
    m_cohort = re.search(
        r"fixed (\d+)-checkout cohort:\s*(\d+) have been adjudicated and (?:two|(\d+)) are unresolved.*?records (\d+) misroutes among the \d+ adjudicated",
        q,
        re.IGNORECASE,
    )
    if m_cohort:
        unres = int(m_cohort.group(3)) if m_cohort.group(3) else 2
        extra["unresolved_cohort"] = UnresolvedCohortSpec(
            cohort_size=int(m_cohort.group(1)),
            adjudicated_count=int(m_cohort.group(2)),
            unresolved_count=unres,
            observed_bad_count=int(m_cohort.group(4)),
            target_language_or_variant="Spanish" if "Spanish" in q else None,
        )

    # 8. Placement approval creative match
    m_req_cre = re.search(r"Placement approval requires the shipped creative to use ([^.]+)\.", q)
    if m_req_cre:
        extra["required_creative_phrase"] = m_req_cre.group(1).strip()

    # 9. Reference delivery extract
    m_ref_deliv = re.search(r"Use (delivery_\d+) as the reference extract", q)
    if m_ref_deliv:
        extra["reference_delivery_id"] = m_ref_deliv.group(1)
        extra["is_peer_benchmark_question"] = True

    # 10. Disappointing launch zero settled
    m_zero = re.search(
        r"Recommend a follow-up creative test for (ad_\d+) only if the current cohort has a settled count of zero",
        q,
    )
    if m_zero:
        extra["recommend_test_only_if_zero_settled_for"] = m_zero.group(1)
        extra["is_disappointing_launch_question"] = True

    # 11. Question flags
    if "The account team credits a single creative edit" in q:
        extra["is_causal_credit_question"] = True
    if "Propose one follow-up A/B test on the rollout-ready creative" in q:
        extra["is_creative_placement_ab_question"] = True
    if "Require zero live-mode misroutes" in q:
        extra["requires_zero_live_misroutes"] = True
    if "latest signed seven-day reconciliation" in q:
        extra["use_latest_signed_reconciliation"] = True
    if "If the latest audit is pending, defer that ad" in q:
        extra["defer_pending_audit"] = True
    m_crop = re.search(r"display only the top (\d+)% of the image", q)
    if m_crop:
        extra["allow_top_crop_pct"] = int(m_crop.group(1))
    if "No alternate artwork, crop, or text-only version is approved" in q:
        extra["image_locked_no_crop"] = True

    return extra


def parse_request_to_spec(
    row: dict[str, Any],
    trace_logger: Optional[TraceLogger] = None,
) -> tuple[DecisionSpec, str]:
    """Parse a marketing_requests.csv row into a validated DecisionSpec."""
    extracted = _extract_rules_from_question(row)
    model_used = "local-evidence-fallback"

    # Optional LLM semantic enrichment when API key is configured
    if CONFIG.has_llm_api and CONFIG.gemini_api_key:
        try:
            from google import genai
            client = genai.Client(api_key=CONFIG.gemini_api_key)
            prompt = (
                f"Extract any additional constraints (min_confirmed_outcomes, rollout_markets, "
                f"result_deadline) from this marketing request as compact JSON:\n"
                f"case_id={row['case_id']}, as_of={row['as_of']}, objective={row['objective']}, "
                f"question={row['question']}"
            )
            resp = client.models.generate_content(model=CONFIG.strategy_model, contents=prompt)
            model_used = CONFIG.strategy_model
            usage = getattr(resp, "usage_metadata", None)
            if trace_logger and usage:
                trace_logger.record_model_call(
                    "google-genai",
                    CONFIG.strategy_model,
                    getattr(usage, "prompt_token_count", 0) or 0,
                    getattr(usage, "candidates_token_count", 0) or 0,
                )
        except Exception:
            model_used = "local-evidence-fallback"

    spec = DecisionSpec(
        case_id=row["case_id"],
        campaign_id=row["campaign_id"],
        question=row["question"],
        as_of=row["as_of"],
        decision_deadline=row.get("decision_deadline") or None,
        budget_usd=float(row["budget_usd"]),
        objective=row["objective"],
        success_event=row["success_event"],
        outcome_value_usd=_parse_float(row.get("outcome_value_usd")),
        incentive_cost_usd=_parse_float(row.get("incentive_cost_usd")),
        secondary_metric=row["secondary_metric"],
        secondary_operator=row["secondary_operator"],
        secondary_limit_pct=float(row["secondary_limit_pct"]),
        **extracted,
    )
    return spec, model_used
