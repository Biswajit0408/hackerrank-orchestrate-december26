"""Video asset keyframe & segment engagement inspector."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from config import DATASET_DIR
from tools.database_tools import get_video_segment_metrics

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


def ms_to_timestamp(ms: int) -> str:
    sec = ms // 1000
    m = sec // 60
    s = sec % 60
    return f"{m:02d}:{s:02d}"


def inspect_video_file(media_rel_path: str) -> dict[str, Any]:
    """Extract basic video metadata (duration, fps, resolution) using OpenCV."""
    full_path: Path = DATASET_DIR / media_rel_path
    if not full_path.exists():
        return {"media_path": media_rel_path, "exists": False, "error": "Video file not found"}
    if not HAS_CV2:
        return {"media_path": media_rel_path, "exists": True, "cv2_available": False}

    cap = cv2.VideoCapture(str(full_path))
    if not cap.isOpened():
        return {"media_path": media_rel_path, "exists": True, "error": "Failed to open video"}
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        dur_s = round(frames / fps, 2) if fps > 0 else None
        return {
            "media_path": media_rel_path,
            "exists": True,
            "width": w,
            "height": h,
            "fps": round(fps, 2),
            "frame_count": int(frames),
            "duration_sec": dur_s,
        }
    finally:
        cap.release()


def analyze_video_segments(delivery_ids: list[str], as_of: str) -> dict[str, list[dict[str, Any]]]:
    """Retrieve and enrich video_segment_metrics for deliveries up to as_of."""
    rows = get_video_segment_metrics(delivery_ids, as_of=as_of)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        did = r["delivery_id"]
        start_ms = int(r["segment_start_ms"])
        end_ms = int(r["segment_end_ms"])
        p_start = int(r.get("playbacks_at_start") or 0)
        p_end = int(r.get("playbacks_at_end") or 0)
        cta = int(r.get("cta_clicks") or 0)
        retention_pct = round((p_end / p_start) * 100.0, 1) if p_start > 0 else None
        cta_rate_pct = round((cta / p_start) * 100.0, 2) if p_start > 0 else None
        enriched = dict(r)
        enriched["timestamp_range"] = f"{ms_to_timestamp(start_ms)}–{ms_to_timestamp(end_ms)}"
        enriched["retention_pct"] = retention_pct
        enriched["cta_rate_pct"] = cta_rate_pct
        grouped.setdefault(did, []).append(enriched)
    return grouped
