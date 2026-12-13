"""Evidence ledger for grounded, auditable recommendations."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from agent.schemas import EvidenceRef


@dataclass
class EvidenceEntry:
    source_id: str
    source_type: str
    detail: str
    ad_id: Optional[str] = None
    scope_id: Optional[str] = None
    delivery_id: Optional[str] = None
    available_by_as_of: bool = True
    confirmed: bool = True


class EvidenceLedger:
    """Tracks all retrieved evidence records and deduplicates citations."""

    def __init__(self) -> None:
        self.entries: list[EvidenceEntry] = []
        self._seen_ids: set[str] = set()

    def add(
        self,
        source_id: str,
        detail: str,
        source_type: str = "report",
        ad_id: Optional[str] = None,
        scope_id: Optional[str] = None,
        delivery_id: Optional[str] = None,
        available_by_as_of: bool = True,
        confirmed: bool = True,
    ) -> None:
        if not source_id:
            return
        if source_id in self._seen_ids:
            return
        self._seen_ids.add(source_id)
        self.entries.append(
            EvidenceEntry(
                source_id=source_id,
                source_type=source_type,
                detail=detail,
                ad_id=ad_id,
                scope_id=scope_id,
                delivery_id=delivery_id,
                available_by_as_of=available_by_as_of,
                confirmed=confirmed,
            )
        )

    def to_refs(self, max_items: int = 12) -> list[EvidenceRef]:
        return [
            EvidenceRef(source_id=e.source_id, detail=e.detail)
            for e in self.entries[:max_items]
        ]

    def has_source(self, source_id: str) -> bool:
        return source_id in self._seen_ids
