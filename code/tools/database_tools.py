"""Indexed SQLite data access layer for all 8 challenge databases."""
from __future__ import annotations

from typing import Any, Optional

from utils.cache import CACHE


def get_case_scopes(case_id: str) -> list[dict[str, Any]]:
    """Return all scopes for case_id from case_scopes.sqlite."""
    conn = CACHE.get_conn("case_scopes")
    rows = conn.execute(
        "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
        (case_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_ad_catalog(campaign_id: Optional[str] = None) -> list[dict[str, Any]]:
    """Return ads from ads.sqlite, optionally filtered by campaign_id."""
    conn = CACHE.get_conn("ads")
    if campaign_id:
        rows = conn.execute(
            "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
            (campaign_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM ads ORDER BY ad_id").fetchall()
    return [dict(r) for r in rows]


def get_ad_by_id(ad_id: str) -> dict[str, Any] | None:
    conn = CACHE.get_conn("ads")
    row = conn.execute("SELECT * FROM ads WHERE ad_id = ?", (ad_id,)).fetchone()
    return dict(row) if row else None


def get_ad_limits(scope_id: str, as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return ad_limits for scope_id, optionally filtered to reported_on <= as_of and effective_on <= as_of."""
    conn = CACHE.get_conn("ad_limits")
    if as_of:
        rows = conn.execute(
            """
            SELECT * FROM ad_limits
            WHERE scope_id = ?
              AND (reported_on IS NULL OR reported_on <= ?)
              AND (effective_on IS NULL OR effective_on <= ?)
            ORDER BY effective_on ASC, reported_on ASC, limit_id ASC
            """,
            (scope_id, as_of, as_of),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM ad_limits WHERE scope_id = ? ORDER BY effective_on ASC, limit_id ASC",
            (scope_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_deliveries_for_scopes(scope_ids: list[str], as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return delivery_report rows for the given scope_ids with delivery_date <= as_of."""
    if not scope_ids:
        return []
    conn = CACHE.get_conn("delivery_report")
    placeholders = ",".join("?" for _ in scope_ids)
    params: list[Any] = list(scope_ids)
    sql = f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders})"
    if as_of:
        sql += " AND delivery_date <= ?"
        params.append(as_of)
    sql += " ORDER BY delivery_date ASC, delivery_id ASC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_delivery_by_id(delivery_id: str, as_of: Optional[str] = None) -> dict[str, Any] | None:
    """Return a single delivery_report row by delivery_id (respecting as_of if provided)."""
    conn = CACHE.get_conn("delivery_report")
    if as_of:
        row = conn.execute(
            "SELECT * FROM delivery_report WHERE delivery_id = ? AND delivery_date <= ?",
            (delivery_id, as_of),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM delivery_report WHERE delivery_id = ?",
            (delivery_id,),
        ).fetchone()
    return dict(row) if row else None


def get_outcome_reports(delivery_ids: list[str], as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return outcome_reports for delivery_ids, filtered to reported_on <= as_of."""
    if not delivery_ids:
        return []
    conn = CACHE.get_conn("outcome_reports")
    placeholders = ",".join("?" for _ in delivery_ids)
    params: list[Any] = list(delivery_ids)
    sql = f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders})"
    if as_of:
        sql += " AND (reported_on IS NULL OR reported_on <= ?)"
        params.append(as_of)
    sql += " ORDER BY reported_on ASC, report_id ASC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_secondary_reports(delivery_ids: list[str], as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return secondary_reports for delivery_ids, filtered to reported_on <= as_of."""
    if not delivery_ids:
        return []
    conn = CACHE.get_conn("secondary_reports")
    placeholders = ",".join("?" for _ in delivery_ids)
    params: list[Any] = list(delivery_ids)
    sql = f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders})"
    if as_of:
        sql += " AND (reported_on IS NULL OR reported_on <= ?)"
        params.append(as_of)
    sql += " ORDER BY reported_on ASC, report_id ASC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_ab_tests_for_deliveries(delivery_ids: list[str], as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return ab_tests rows referencing any of delivery_ids, filtered to reported_on <= as_of."""
    if not delivery_ids:
        return []
    conn = CACHE.get_conn("ab_tests")
    placeholders = ",".join("?" for _ in delivery_ids)
    params: list[Any] = list(delivery_ids)
    sql = f"SELECT * FROM ab_tests WHERE delivery_id IN ({placeholders})"
    if as_of:
        sql += " AND (reported_on IS NULL OR reported_on <= ?)"
        params.append(as_of)
    sql += " ORDER BY comparison_id ASC, arm_id ASC"
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return []
    # Also fetch all arms belonging to the matched comparison_ids (respecting as_of)
    comp_ids = sorted({r["comparison_id"] for r in rows})
    c_placeholders = ",".join("?" for _ in comp_ids)
    c_params: list[Any] = list(comp_ids)
    c_sql = f"SELECT * FROM ab_tests WHERE comparison_id IN ({c_placeholders})"
    if as_of:
        c_sql += " AND (reported_on IS NULL OR reported_on <= ?)"
        c_params.append(as_of)
    c_sql += " ORDER BY comparison_id ASC, arm_id ASC"
    full_rows = conn.execute(c_sql, c_params).fetchall()
    return [dict(r) for r in full_rows]


def get_video_segment_metrics(delivery_ids: list[str], as_of: Optional[str] = None) -> list[dict[str, Any]]:
    """Return video_segment_metrics for delivery_ids, filtered to reported_on <= as_of."""
    if not delivery_ids:
        return []
    conn = CACHE.get_conn("video_segment_metrics")
    placeholders = ",".join("?" for _ in delivery_ids)
    params: list[Any] = list(delivery_ids)
    sql = f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({placeholders})"
    if as_of:
        sql += " AND (reported_on IS NULL OR reported_on <= ?)"
        params.append(as_of)
    sql += " ORDER BY delivery_id ASC, segment_start_ms ASC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]
