"""Data Intelligence Agent: Retrieves brief, scopes, point-in-time performance, and evidence."""
from __future__ import annotations

from typing import Any

from agent.schemas import DecisionSpec
from tools.brief_retriever import get_client_brief
from tools.database_tools import (
    get_ad_by_id,
    get_ad_catalog,
    get_case_scopes,
    get_delivery_by_id,
    get_outcome_reports,
    get_secondary_reports,
)
from tools.evidence_ledger import EvidenceLedger
from tools.performance_analytics import analyze_scope_deliveries


def run_data_intelligence(
    spec: DecisionSpec,
    ledger: EvidenceLedger,
) -> dict[str, Any]:
    """Gather all point-in-time evidence for the request."""
    brief = get_client_brief(spec.campaign_id)
    if brief.get("found") and brief.get("brief_file"):
        ledger.add(
            source_id=brief["brief_file"],
            source_type="brief",
            detail=f"Campaign brief for {spec.campaign_id} ({brief.get('title', '')}).",
        )

    scopes = get_case_scopes(spec.case_id)
    for s in scopes:
        elig_str = "eligible" if s.get("eligible") else "ineligible"
        cap_str = f"max_spend_usd={s.get('max_spend_usd')}" if s.get("max_spend_usd") is not None else "no scope cap"
        ledger.add(
            source_id=s["scope_id"],
            source_type="scope",
            scope_id=s["scope_id"],
            detail=f"{s.get('region')} ({s.get('audience')}) is {elig_str} with {cap_str}.",
        )

    ads = get_ad_catalog(spec.campaign_id)
    ad_map = {a["ad_id"]: a for a in ads}

    deliveries = analyze_scope_deliveries(spec, scopes)
    for d in deliveries:
        # Ensure ad_info is loaded even if ad is from a peer or another campaign
        if d["ad_id"] not in ad_map:
            extra_ad = get_ad_by_id(d["ad_id"])
            if extra_ad:
                ad_map[d["ad_id"]] = extra_ad

        ledger.add(
            source_id=d["delivery_id"],
            source_type="delivery",
            ad_id=d["ad_id"],
            scope_id=d["scope_id"],
            delivery_id=d["delivery_id"],
            detail=f"{d['ad_id']} in {d.get('region')} spent ${d['spend_usd']:.2f} on {d['delivery_date']}.",
        )
        out_rep = d.get("outcome_report")
        if out_rep:
            ledger.add(
                source_id=out_rep["report_id"],
                source_type="outcome_report",
                ad_id=d["ad_id"],
                scope_id=d["scope_id"],
                delivery_id=d["delivery_id"],
                confirmed=(d["outcome_status"] == "confirmed"),
                detail=(
                    f"{d['ad_id']} ({d.get('region')}): {d['outcome_count']} confirmed {spec.success_event}."
                    if d["outcome_status"] == "confirmed"
                    else f"{d['ad_id']} ({d.get('region')}): outcome {spec.success_event} is {d['outcome_status']} as of {spec.as_of}."
                ),
            )
        sec_rep = d.get("secondary_report")
        if sec_rep:
            ledger.add(
                source_id=sec_rep["report_id"],
                source_type="secondary_report",
                ad_id=d["ad_id"],
                scope_id=d["scope_id"],
                delivery_id=d["delivery_id"],
                confirmed=(d["secondary_status"] == "confirmed"),
                detail=(
                    f"{d['ad_id']} ({d.get('region')}): {spec.secondary_metric}={d['secondary_rate_pct']}% ({d['secondary_num']}/{d['secondary_den']})."
                    if d["secondary_status"] == "confirmed"
                    else f"{d['ad_id']} ({d.get('region')}): {spec.secondary_metric} is {d['secondary_status']} (settles {sec_rep.get('settles_on')})."
                ),
            )
        ad_lim = d.get("ad_limit")
        if ad_lim:
            ledger.add(
                source_id=ad_lim["limit_id"],
                source_type="ad_limit",
                ad_id=d["ad_id"],
                scope_id=d["scope_id"],
                detail=f"{d['ad_id']} cap=${ad_lim.get('max_spend_usd')} (effective {ad_lim.get('effective_on')}): {ad_lim.get('reason', '')}",
            )

    # Peer / reference delivery if specified
    ref_delivery_info = None
    if spec.reference_delivery_id:
        ref_d = get_delivery_by_id(spec.reference_delivery_id, as_of=spec.as_of)
        if ref_d:
            ref_ad = get_ad_by_id(ref_d["ad_id"])
            ref_outs = get_outcome_reports([ref_d["delivery_id"]], as_of=spec.as_of)
            ref_secs = get_secondary_reports([ref_d["delivery_id"]], as_of=spec.as_of)
            ref_delivery_info = {
                "delivery": ref_d,
                "ad": ref_ad,
                "outcomes": ref_outs,
                "secondaries": ref_secs,
            }
            ledger.add(
                source_id=ref_d["delivery_id"],
                source_type="reference_delivery",
                ad_id=ref_d["ad_id"],
                delivery_id=ref_d["delivery_id"],
                detail=f"Reference extract {ref_d['delivery_id']} ({ref_ad.get('brand') if ref_ad else ref_d['ad_id']}) spent ${ref_d['spend_usd']:.2f}, {ref_d['clicks']} clicks.",
            )

    return {
        "brief": brief,
        "scopes": scopes,
        "ads": ad_map,
        "deliveries": deliveries,
        "reference_delivery": ref_delivery_info,
    }
