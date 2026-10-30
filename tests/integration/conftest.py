import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from cells.model.resource_spec import ResourceSpec
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_resource

# Defaults match docker-compose.yml.
HOST = os.environ.get("CELLS_TEST_MYSQL_HOST", "127.0.0.1")
PORT = os.environ.get("CELLS_TEST_MYSQL_PORT", "3307")
PASSWORD = os.environ.get("CELLS_TEST_MYSQL_PASSWORD", "cells_test")
DATABASES = ("cells_a", "cells_b", "cells_shared")


def mysql_url(database: str) -> str:
    return f"mysql+aiomysql://root:{PASSWORD}@{HOST}:{PORT}/{database}"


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


@pytest.fixture(scope="session", autouse=True)
def mysql_available() -> None:
    try:
        asyncio.run(_drop_test_tables())
    except Exception as exc:
        pytest.fail(
            f"MySQL not reachable at {HOST}:{PORT}; run `docker compose up -d --wait` ({exc!r})",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    await _drop_test_tables()
    yield
    await _drop_test_tables()


@pytest.fixture
async def pools() -> AsyncIterator[PoolManager]:
    manager = PoolManager({"db": DB_KIND})
    yield manager
    await manager.close()


@pytest.fixture
def counting_pools() -> tuple[PoolManager, list[str]]:
    created: list[str] = []

    def create(spec: ResourceSpec) -> Any:
        created.append(spec.id)
        return DB_KIND.create(spec)

    return PoolManager({"db": DB_KIND._replace(create=create)}), created
