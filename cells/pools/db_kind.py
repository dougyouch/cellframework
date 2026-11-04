from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from cells.model.resource_spec import ResourceSpec
from cells.pools.database_url import is_encrypted_database_url
from cells.pools.resource_kind import ResourceKind

# The resource type that `db_session` opens, and the name of a cell's primary database.
DB_TYPE = "db"
PRIMARY_DATABASE = "db"


async def _create_engine(spec: ResourceSpec) -> AsyncEngine:
    return create_async_engine(
        spec.url,
        pool_size=spec.options["pool_size"],
        max_overflow=spec.options["max_overflow"],
        pool_timeout=spec.options["pool_timeout"],
        pool_pre_ping=True,
    )


async def _dispose_engine(engine: AsyncEngine) -> None:
    await engine.dispose()


DB_KIND = ResourceKind(
    create=_create_engine, close=_dispose_engine, is_encrypted=is_encrypted_database_url
)
