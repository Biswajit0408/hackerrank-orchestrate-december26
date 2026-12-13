"""Multimodal creative asset inspector for images and ad copy."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from config import DATASET_DIR
from utils.cache import CACHE

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def inspect_image_asset(media_rel_path: str) -> dict[str, Any]:
    """Inspect a local image file using PIL (with caching)."""
    cached = CACHE.get_media(media_rel_path)
    if cached is not None:
        return cached

    full_path: Path = DATASET_DIR / media_rel_path
    if not full_path.exists():
        info = {
            "media_path": media_rel_path,
            "exists": False,
            "media_type": "image",
            "error": "File not found on disk",
        }
        CACHE.set_media(media_rel_path, info)
        return info

    info: dict[str, Any] = {
        "media_path": media_rel_path,
        "exists": True,
        "media_type": "image",
        "file_size_bytes": full_path.stat().st_size,
    }
    if HAS_PIL:
        try:
            with Image.open(full_path) as img:
                w, h = img.size
                info["width"] = w
                info["height"] = h
                info["format"] = img.format
                info["mode"] = img.mode
                info["aspect_ratio"] = round(w / h, 3) if h else None
        except Exception as exc:
            info["error"] = f"PIL failed: {exc}"
    else:
        info["pil_available"] = False

    CACHE.set_media(media_rel_path, info)
    return info


def inspect_creative_assets(ads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Inspect creative metadata and local media files for a list of ads."""
    results = []
    for ad in ads:
        mpath = ad.get("media_path") or ""
        ext = Path(mpath).suffix.lower() if mpath else ""
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            media_info = inspect_image_asset(mpath)
        elif ext in {".mp4", ".mov", ".avi", ".webm"}:
            full_path = DATASET_DIR / mpath
            media_info = {
                "media_path": mpath,
                "exists": full_path.exists(),
                "media_type": "video",
                "file_size_bytes": full_path.stat().st_size if full_path.exists() else 0,
            }
        else:
            media_info = {
                "media_path": mpath or None,
                "exists": False,
                "media_type": "text_only" if not mpath else "unknown",
            }
        results.append(
            {
                "ad_id": ad["ad_id"],
                "ad_source": ad.get("ad_source"),
                "brand": ad.get("brand"),
                "ad_copy": ad.get("ad_copy"),
                "cta": ad.get("cta"),
                "media_info": media_info,
            }
        )
    return results
