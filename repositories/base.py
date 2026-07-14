from datetime import datetime

from database.connection import Database


class BaseRepository:
    """Provide shared database access and row helpers for repositories."""

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _parse_datetime(value: datetime | str | None) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        return datetime.fromisoformat(value)

    @staticmethod
    def _serialize_datetime(value: datetime | None) -> datetime | None:
        return value

    @staticmethod
    def _row_to_dict(row: object | None) -> dict | None:
        return dict(row) if row is not None else None
