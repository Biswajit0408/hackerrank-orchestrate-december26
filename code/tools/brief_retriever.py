"""Client campaign brief retriever."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config import CAMPAIGN_BRIEFS_DIR
from utils.cache import CACHE


_INDEX_BUILT = False
_CAMPAIGN_FILE_MAP: dict[str, Path] = {}


def _build_index() -> None:
    global _INDEX_BUILT
    if _INDEX_BUILT:
        return
    for md_path in sorted(CAMPAIGN_BRIEFS_DIR.glob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        m = re.search(r"Campaign ID\*\*?\s*`?(campaign_\d+)`?", text, re.IGNORECASE)
        if m:
            _CAMPAIGN_FILE_MAP[m.group(1)] = md_path
    _INDEX_BUILT = True


def get_client_brief(campaign_id: str) -> dict[str, Any]:
    """Retrieve and parse the markdown campaign brief for campaign_id."""
    cached = CACHE.get_brief(campaign_id)
    if cached is not None:
        return cached

    _build_index()
    md_path = _CAMPAIGN_FILE_MAP.get(campaign_id)
    if not md_path or not md_path.exists():
        return {
            "campaign_id": campaign_id,
            "found": False,
            "brief_file": None,
            "title": None,
            "raw_text": "",
        }

    text = md_path.read_text(encoding="utf-8")
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    budget_match = re.search(r"Total budget\*\*?\s*USD\s*([\d,.]+)", text, re.IGNORECASE)
    testing_match = re.search(r"Testing allowance\*\*?\s*Up to USD\s*([\d,.]+)", text, re.IGNORECASE)
    primary_match = re.search(r"Primary metric\*\*?\s*(.+)", text, re.IGNORECASE)
    outcome_match = re.search(r"Qualifying outcome\*\*?\s*(.+)", text, re.IGNORECASE)
    deadline_match = re.search(r"Decision deadline\*\*?\s*(.+)", text, re.IGNORECASE)

    parsed = {
        "campaign_id": campaign_id,
        "found": True,
        "brief_file": f"campaign_briefs/{md_path.name}",
        "title": title_match.group(1).strip() if title_match else md_path.stem,
        "total_budget_usd": float(budget_match.group(1).replace(",", "")) if budget_match else None,
        "testing_allowance_usd": float(testing_match.group(1).replace(",", "")) if testing_match else None,
        "primary_metric_desc": primary_match.group(1).strip() if primary_match else None,
        "qualifying_outcome_desc": outcome_match.group(1).strip() if outcome_match else None,
        "decision_deadline_desc": deadline_match.group(1).strip() if deadline_match else None,
        "raw_text": text,
    }
    CACHE.set_brief(campaign_id, parsed)
    return parsed
