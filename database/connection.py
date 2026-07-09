from contextlib import asynccontextmanager
from pathlib import Path
import aiosqlite

class Database:
    """Um wrapper assíncrono simples para persistência baseada em SQLite."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    @asynccontextmanager
    async def connect(self):
        """Abra uma conexão com acesso a linhas pelo nome da coluna."""

        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._db_path) as connection:
            await connection.execute("PRAGMA foreign_keys = ON")                                                                                                                                                             
            # await connection.execute("PRAGMA journal_mode = WAL")
            await connection.execute("PRAGMA busy_timeout = 5000")
            connection.row_factory = aiosqlite.Row
            yield connection

    async def initialize(self, schema_sql: str) -> None:
        """Crie tabelas de banco de dados a partir do esquema fornecido."""

        async with self.connect() as connection:
            await connection.executescript(schema_sql)
            await connection.commit()
