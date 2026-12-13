"""Caching utilities for campaign briefs, SQLite connections, and media inspection."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from config import SQLITE_PATHS


class DataCache:
    """Thread-safe/process-local cache for SQLite connections, briefs, and media analyses."""

    def __init__(self) -> None:
        self._connections: dict[str, sqlite3.Connection] = {}
        self._briefs: dict[str, dict[str, Any]] = {}
        self._media_cache: dict[str, dict[str, Any]] = {}

    def get_conn(self, db_name: str) -> sqlite3.Connection:
        if db_name not in self._connections:
            path: Path = SQLITE_PATHS[db_name]
            conn = sqlite3.connect(str(path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._connections[db_name] = conn
        return self._connections[db_name]

    def get_brief(self, campaign_id: str) -> dict[str, Any] | None:
        return self._briefs.get(campaign_id)

    def set_brief(self, campaign_id: str, data: dict[str, Any]) -> None:
        self._briefs[campaign_id] = data

    def get_media(self, media_path: str) -> dict[str, Any] | None:
        return self._media_cache.get(media_path)

    def set_media(self, media_path: str, data: dict[str, Any]) -> None:
        self._media_cache[media_path] = data

    def close_all(self) -> None:
        for conn in self._connections.values():
            try:
                conn.close()
            except Exception:
                pass
        self._connections.clear()


CACHE = DataCache()
