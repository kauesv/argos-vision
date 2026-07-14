from contextlib import asynccontextmanager
from typing import Any

import asyncpg


def _to_postgres_placeholders(query: str) -> str:
    index = 1
    parts: list[str] = []
    for char in query:
        if char == "?":
            parts.append(f"${index}")
            index += 1
        else:
            parts.append(char)
    return "".join(parts)


class Cursor:
    def __init__(
        self,
        rows: list[asyncpg.Record] | None = None,
        *,
        lastrowid: int | None = None,
    ) -> None:
        self._rows = rows or []
        self._index = 0
        self.lastrowid = lastrowid

    async def fetchone(self) -> asyncpg.Record | None:
        if self._index >= len(self._rows):
            return None

        row = self._rows[self._index]
        self._index += 1
        return row

    async def fetchall(self) -> list[asyncpg.Record]:
        return list(self._rows)


class Connection:
    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection
        self.row_factory = None

    @staticmethod
    def _normalize_params(args: tuple[Any, ...]) -> tuple[Any, ...]:
        if len(args) == 1 and isinstance(args[0], (tuple, list)):
            return tuple(args[0])
        return args

    async def execute(self, query: str, *args: Any) -> Cursor:
        normalized_args = self._normalize_params(args)
        normalized_query = _to_postgres_placeholders(query)
        lowered_query = normalized_query.lstrip().lower()
        returns_rows = lowered_query.startswith("select") or " returning " in lowered_query

        if returns_rows:
            rows = await self._connection.fetch(normalized_query, *normalized_args)
            lastrowid = rows[0][0] if rows and " returning " in lowered_query else None
            return Cursor(rows, lastrowid=lastrowid)

        await self._connection.execute(normalized_query, *normalized_args)
        return Cursor()

    async def executescript(self, script: str) -> None:
        await self._connection.execute(script)

    async def commit(self) -> None:
        return None

class Database:
    """Um wrapper async simples para persistencia baseada em PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._pool: asyncpg.Pool | None = None

    async def open(self) -> None:
        if self._pool is None:
            self._pool = await asyncpg.create_pool(self._database_url)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def __aenter__(self) -> "Database":
        await self.open()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    @asynccontextmanager
    async def connect(self):
        """Abra uma conexão com acesso a linhas pelo nome da coluna."""

        await self.open()
        if self._pool is None:
            raise RuntimeError("Database pool was not initialized.")

        connection = await self._pool.acquire()
        try:
            yield Connection(connection)
        finally:
            await self._pool.release(connection)

    async def initialize(self, schema_sql: str) -> None:
        """Crie tabelas de banco de dados a partir do esquema fornecido."""

        await self.open()
        async with self.connect() as connection:
            await connection.executescript(schema_sql)
