import os
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlparse

import asyncpg
import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from redis.exceptions import RedisError
from rq import Queue
from rq.serializers import JSONSerializer

from config import Settings, get_settings
from database.connection import Database
from infrastructure.queue.factory import build_queue_service
from infrastructure.queue.rq import build_redis_connection
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


load_dotenv(override=True)

_PROTECTED_DATABASE_NAMES = {"argos_vision", "postgres", "template0", "template1"}


def _database_name_from_url(database_url: str) -> str:
    return Path(urlparse(database_url).path).name.lower()


def _is_safe_test_database_url(database_url: str) -> bool:
    database_name = _database_name_from_url(database_url)
    if database_name in _PROTECTED_DATABASE_NAMES:
        return False
    return "test" in database_name or os.getenv("ALLOW_TEST_DB_TRUNCATE") == "1"


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


async def _ensure_test_database_exists(database_url: str) -> None:
    parsed_url = urlparse(database_url)
    database_name = _database_name_from_url(database_url)
    admin_database_url = parsed_url._replace(path="/postgres").geturl()

    connection = await asyncpg.connect(admin_database_url)
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1",
            database_name,
        )
        if exists:
            return

        await connection.execute(f"CREATE DATABASE {_quote_identifier(database_name)}")
    except asyncpg.DuplicateDatabaseError:
        return
    finally:
        await connection.close()


async def _truncate_database(database: Database) -> None:
    async with database.connect() as connection:
        await connection.execute("TRUNCATE TABLE guild RESTART IDENTITY CASCADE")
        await connection.commit()


@pytest_asyncio.fixture
async def integration_database(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run Postgres integration tests.")
    if not _is_safe_test_database_url(database_url):
        pytest.skip(
            "TEST_DATABASE_URL must point to a disposable test database. "
            "Use a database name containing `test`; protected databases are never truncated."
        )

    await _ensure_test_database_exists(database_url)

    monkeypatch.setenv("DISCORD_TOKEN", "test-token")
    monkeypatch.setenv("API_KEY_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    get_settings.cache_clear()

    database = Database(database_url)
    schema_sql = Path("database/schemas/tables.sql").read_text(encoding="utf-8")
    await database.initialize(schema_sql)
    await _truncate_database(database)

    try:
        yield database
    finally:
        await _truncate_database(database)
        await database.close()
        get_settings.cache_clear()


@pytest_asyncio.fixture
async def ai_repository(integration_database):
    return AiAnalysisRepository.build(integration_database)


@pytest.fixture
def integration_queue_service():
    redis_url = os.getenv("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to run Redis/RQ integration tests.")

    settings = Settings(
        DISCORD_TOKEN="test-token",
        REDIS_URL=redis_url,
        RQ_RETRY_MAX=0,
        RQ_JOB_TTL=60,
        RQ_RESULT_TTL=60,
        RQ_FAILURE_TTL=60,
    )
    connection = build_redis_connection(settings)
    queue_name = f"test-ai-analysis-collection-{uuid4().hex}"
    queue = Queue(
        name=queue_name,
        connection=connection,
        default_timeout=settings.rq_job_timeout,
        serializer=JSONSerializer,
    )
    try:
        connection.ping()
        queue.empty()
    except RedisError as exc:
        connection.close()
        pytest.skip(f"TEST_REDIS_URL is set, but Redis is not available: {exc}")
    service = build_queue_service(settings, {queue.name: queue})

    try:
        yield service, queue
    finally:
        queue.delete(delete_jobs=True)
        connection.close()
