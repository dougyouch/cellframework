import asyncio
import os
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from cells.model.resource_spec import ResourceSpec
from cells.pools.db_kind import DB_KIND
from cells.pools.es_kind import ES_KIND
from cells.pools.pool_manager import PoolManager
from cells.pools.sqs_kind import SQS_KIND
from tests.builders import make_resource

# Defaults match docker-compose.yml.
HOST = os.environ.get("CELLS_TEST_MYSQL_HOST", "127.0.0.1")
PORT = os.environ.get("CELLS_TEST_MYSQL_PORT", "3307")
PASSWORD = os.environ.get("CELLS_TEST_MYSQL_PASSWORD", "cells_test")
DATABASES = ("cells_a", "cells_b", "cells_shared")
PG_HOST = os.environ.get("CELLS_TEST_PG_HOST", "127.0.0.1")
PG_PORT = os.environ.get("CELLS_TEST_PG_PORT", "5433")
PG_PASSWORD = os.environ.get("CELLS_TEST_PG_PASSWORD", "cells_test")
ES_URL = os.environ.get("CELLS_TEST_ES_URL", "http://127.0.0.1:9201")
SQS_ENDPOINT = os.environ.get("CELLS_TEST_SQS_ENDPOINT", "http://127.0.0.1:9325")
REGION = "us-east-1"

# ElasticMQ accepts any credentials; boto needs some to sign requests.
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")


def mysql_url(database: str) -> str:
    return f"mysql+aiomysql://root:{PASSWORD}@{HOST}:{PORT}/{database}"


def postgres_url(database: str, driver: str = "postgresql+asyncpg") -> str:
    return f"{driver}://postgres:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{database}"


def postgres_resource(resource_id: str, database: str, pool_size: int = 2) -> ResourceSpec:
    return make_resource(
        id=resource_id,
        url=postgres_url(database),
        options={"pool_size": pool_size, "max_overflow": 0, "pool_timeout": 5},
    )


def dbos_resource(resource_id: str, database: str) -> ResourceSpec:
    return make_resource(
        id=resource_id,
        type="dbos",
        url=postgres_url(database, driver="postgresql"),
        options={"pool_size": 3},
    )


def mysql_resource(resource_id: str, database: str, pool_size: int) -> ResourceSpec:
    return make_resource(
        id=resource_id,
        url=mysql_url(database),
        options={"pool_size": pool_size, "max_overflow": 0, "pool_timeout": 5},
    )


def admin_engine(database: str) -> AsyncEngine:
    return create_async_engine(mysql_url(database), poolclass=NullPool)


async def _drop_test_tables() -> None:
    for database in DATABASES:
        engine = admin_engine(database)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("DROP TABLE IF EXISTS t"))
        finally:
            await engine.dispose()


def es_resource(resource_id: str) -> ResourceSpec:
    return make_resource(
        id=resource_id,
        type="es",
        region=REGION,
        url=ES_URL,
        options={"connections_per_node": 2, "request_timeout": 10, "max_retries": 1},
    )


def sqs_resource(resource_id: str, queue_url: str) -> ResourceSpec:
    return make_resource(
        id=resource_id,
        type="sqs",
        region=REGION,
        url=queue_url,
        options={"endpoint_url": SQS_ENDPOINT, "max_pool_connections": 4},
    )


def _wait_for_http(name: str, url: str, is_ready: Callable[[httpx.Response], bool]) -> None:
    deadline = time.monotonic() + 90
    while True:
        try:
            if is_ready(httpx.get(url, timeout=2)):
                return
        except httpx.HTTPError:
            pass
        if time.monotonic() > deadline:
            pytest.fail(
                f"{name} not ready at {url}; run `docker compose up -d --wait`", pytrace=False
            )
        time.sleep(1)


def _wait_for_postgres() -> None:
    async def ping() -> None:
        engine = create_async_engine(postgres_url("postgres"), poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        finally:
            await engine.dispose()

    try:
        asyncio.run(ping())
    except Exception as exc:
        pytest.fail(
            f"Postgres not reachable at {PG_HOST}:{PG_PORT}; run `docker compose up -d --wait` "
            f"({exc!r})",
            pytrace=False,
        )


@pytest.fixture(scope="session", autouse=True)
def services_available() -> None:
    try:
        asyncio.run(_drop_test_tables())
    except Exception as exc:
        pytest.fail(
            f"MySQL not reachable at {HOST}:{PORT}; run `docker compose up -d --wait` ({exc!r})",
            pytrace=False,
        )
    _wait_for_postgres()
    _wait_for_http("Elasticsearch", ES_URL, lambda response: response.status_code == 200)
    _wait_for_http("ElasticMQ", SQS_ENDPOINT, lambda response: response.status_code < 500)


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    await _drop_test_tables()
    yield
    await _drop_test_tables()


@pytest.fixture
async def pools() -> AsyncIterator[PoolManager]:
    manager = PoolManager({"db": DB_KIND, "es": ES_KIND, "sqs": SQS_KIND}, require_encryption=False)
    yield manager
    await manager.close()


@pytest.fixture
def counting_pools() -> tuple[PoolManager, list[str]]:
    created: list[str] = []

    async def create(spec: ResourceSpec) -> Any:
        created.append(spec.id)
        return await DB_KIND.create(spec)

    return PoolManager({"db": DB_KIND._replace(create=create)}, require_encryption=False), created
