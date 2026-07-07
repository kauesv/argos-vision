from __future__ import annotations

from datetime import datetime

from aiosqlite import Row

from database.connection import Database


class BaseRepository:
    """Provide shared database access and row helpers for repositories."""

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value)

    @staticmethod
    def _serialize_datetime(value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.isoformat()

    @staticmethod
    def _row_to_dict(row: Row | None) -> dict | None:
        return dict(row) if row is not None else None
