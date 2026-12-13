"""Point-in-time performance analytics over delivery, outcome, secondary, and limit tables."""
from __future__ import annotations

from typing import Any, Optional

from agent.schemas import DecisionSpec
from tools.database_tools import (
    get_ad_limits,
    get_deliveries_for_scopes,
    get_outcome_reports,
    get_secondary_reports,
)


def _is_placeholder_outcome(row: dict[str, Any]) -> bool:
    mdef = (row.get("measurement_definition") or "").lower()
    if "dashboard placeholder" in mdef:
        return True
    if "operational" in mdef and "signed" not in mdef:
        return True
    return False


def _is_pending_outcome(row: dict[str, Any], as_of: str) -> bool:
    if row.get("count") is None:
        return True
    settles = row.get("settles_on")
    if settles and settles > as_of:
        return True
    mdef = (row.get("measurement_definition") or "").lower()
    if "qualification review still open" in mdef or "still open" in mdef:
        return True
    return False


def select_best_outcome_report(
    reports: list[dict[str, Any]],
    success_event: str,
    as_of: str,
    prefer_signed: bool = False,
) -> dict[str, Any] | None:
    """Select the most authoritative outcome report for success_event available by as_of."""
    matching = [
        r for r in reports
        if r["event"] == success_event and (r["reported_on"] is None or r["reported_on"] <= as_of)
    ]
    if not matching:
        # Fallback to stage == 'outcome' if event name has slight variation
        matching = [
            r for r in reports
            if r.get("stage") == "outcome" and (r["reported_on"] is None or r["reported_on"] <= as_of)
        ]
    if not matching:
        return None

    # Exclude dashboard placeholders when real/signed reports exist
    non_placeholder = [r for r in matching if not _is_placeholder_outcome(r)]
    pool = non_placeholder if non_placeholder else matching

    # Prefer settled/confirmed reports over pending if both exist at or before as_of
    settled = [r for r in pool if not _is_pending_outcome(r, as_of)]
    if settled:
        # If prefer_signed, prioritize signed reconciliation
        if prefer_signed:
            signed = [
                r for r in settled
                if "signed" in (r.get("measurement_definition") or "").lower()
                or "final" in (r.get("measurement_definition") or "").lower()
            ]
            if signed:
                return sorted(signed, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]
        return sorted(settled, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]

    # Otherwise return latest pending report
    return sorted(pool, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]


def select_best_secondary_report(
    reports: list[dict[str, Any]],
    secondary_metric: str,
    as_of: str,
) -> dict[str, Any] | None:
    """Select the latest secondary report for secondary_metric available by as_of."""
    matching = [
        r for r in reports
        if r["metric"] == secondary_metric and (r["reported_on"] is None or r["reported_on"] <= as_of)
    ]
    if not matching:
        # Fallback: if there is only one secondary metric reported for this delivery, use it if needed
        all_avail = [r for r in reports if (r["reported_on"] is None or r["reported_on"] <= as_of)]
        if not all_avail:
            return None
        matching = all_avail

    # Prefer settled (numerator not None and settles_on <= as_of or None)
    settled = [
        r for r in matching
        if r.get("numerator") is not None and (not r.get("settles_on") or r["settles_on"] <= as_of)
    ]
    if settled:
        return sorted(settled, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]
    return sorted(matching, key=lambda x: (x.get("reported_on") or "", x["report_id"]))[-1]


def resolve_ad_limit(
    scope_id: str,
    ad_id: str,
    as_of: str,
) -> dict[str, Any] | None:
    """Return the latest effective ad_limit for (scope_id, ad_id) as of as_of."""
    limits = get_ad_limits(scope_id, as_of=as_of)
    matching = [l for l in limits if l["ad_id"] == ad_id]
    if not matching:
        return None
    return matching[-1]


def analyze_scope_deliveries(
    spec: DecisionSpec,
    scopes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute point-in-time performance for every (scope, ad, delivery) in the case."""
    scope_map = {s["scope_id"]: s for s in scopes}
    scope_ids = list(scope_map.keys())
    deliveries = get_deliveries_for_scopes(scope_ids, as_of=spec.as_of)
    delivery_ids = [d["delivery_id"] for d in deliveries]

    outcomes = get_outcome_reports(delivery_ids, as_of=spec.as_of)
    secondaries = get_secondary_reports(delivery_ids, as_of=spec.as_of)

    out_by_deliv: dict[str, list[dict[str, Any]]] = {}
    for o in outcomes:
        out_by_deliv.setdefault(o["delivery_id"], []).append(o)

    sec_by_deliv: dict[str, list[dict[str, Any]]] = {}
    for s in secondaries:
        sec_by_deliv.setdefault(s["delivery_id"], []).append(s)

    results: list[dict[str, Any]] = []
    for d in deliveries:
        did = d["delivery_id"]
        sid = d["scope_id"]
        ad_id = d["ad_id"]
        scope = scope_map[sid]

        out_rep = select_best_outcome_report(
            out_by_deliv.get(did, []),
            spec.success_event,
            spec.as_of,
            prefer_signed=spec.use_latest_signed_reconciliation,
        )
        sec_rep = select_best_secondary_report(
            sec_by_deliv.get(did, []),
            spec.secondary_metric,
            spec.as_of,
        )
        ad_limit = resolve_ad_limit(sid, ad_id, spec.as_of)

        # Outcome status & value
        spend = float(d["spend_usd"]) if d.get("spend_usd") is not None else 0.0
        if out_rep is None:
            out_count: Optional[int] = None
            out_status = "unavailable"
        elif _is_pending_outcome(out_rep, spec.as_of):
            out_count = None
            out_status = "pending"
        else:
            out_count = int(out_rep["count"])
            out_status = "confirmed"

        # Primary metric calculation
        cpo: Optional[float] = None
        if out_status == "confirmed" and out_count is not None and out_count > 0:
            cpo = round(spend / out_count, 2)

        # Secondary metric calculation
        if sec_rep is None:
            sec_rate_pct: Optional[float] = None
            sec_status = "unavailable"
            sec_num = None
            sec_den = None
        elif sec_rep.get("numerator") is None or (sec_rep.get("settles_on") and sec_rep["settles_on"] > spec.as_of):
            sec_rate_pct = None
            sec_status = "pending"
            sec_num = sec_rep.get("numerator")
            sec_den = sec_rep.get("denominator")
        else:
            sec_num = int(sec_rep["numerator"])
            sec_den = int(sec_rep["denominator"]) if sec_rep.get("denominator") is not None else 0
            if sec_den > 0:
                sec_rate_pct = round((sec_num / sec_den) * 100.0, 2)
                sec_status = "confirmed"
            else:
                sec_rate_pct = None
                sec_status = "unavailable"

        results.append(
            {
                "delivery_id": did,
                "scope_id": sid,
                "ad_id": ad_id,
                "delivery_date": d["delivery_date"],
                "region": scope.get("region"),
                "country": scope.get("country"),
                "audience": scope.get("audience"),
                "platform": scope.get("platform"),
                "channel": scope.get("channel"),
                "language": scope.get("language"),
                "scope_eligible": bool(scope.get("eligible", 0)),
                "scope_max_spend_usd": scope.get("max_spend_usd"),
                "ad_limit": ad_limit,
                "impressions": d.get("impressions"),
                "clicks": d.get("clicks"),
                "interactions": d.get("interactions"),
                "video_starts": d.get("video_starts"),
                "spend_usd": spend,
                "outcome_report": out_rep,
                "outcome_count": out_count,
                "outcome_status": out_status,
                "cost_per_outcome": cpo,
                "secondary_report": sec_rep,
                "secondary_num": sec_num,
                "secondary_den": sec_den,
                "secondary_rate_pct": sec_rate_pct,
                "secondary_status": sec_status,
                "all_outcome_reports": out_by_deliv.get(did, []),
            }
        )

    return results
