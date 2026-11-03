"""PostgreSQL row-level security: the database itself refuses what the ORM guard cannot see."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import NullPool

from cells.context.active_tenant import tenant_scope
from cells.context.cell_context import CellContext
from cells.context.tenant_owned import TenantOwned
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.rls.policy_statements import row_level_security_statements
from cells.rls.tenant_owned_tables import tenant_owned_tables
from cells.rls.tenant_setting import DEFAULT_TENANT_SETTING
from tests.builders import make_cell
from tests.integration.conftest import PG_HOST, PG_PORT, postgres_resource, postgres_url

pytestmark = pytest.mark.integration

APP_ROLE = "cells_rls_app"
APP_PASSWORD = "cells_rls_app_pw"


class Base(DeclarativeBase):
    pass


class Referral(TenantOwned, Base):
    __tablename__ = "rls_referrals"
    id: Mapped[int] = mapped_column(primary_key=True)
    body: Mapped[str]


async def _as_admin(*statements: str) -> None:
    engine = create_async_engine(postgres_url("cells_pg"), poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def _create_schema() -> None:
    await _as_admin(
        "DROP TABLE IF EXISTS rls_referrals",
        f"""DO $$ BEGIN
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}';
              END IF;
            END $$""",
    )
    engine = create_async_engine(postgres_url("cells_pg"), poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for statement in row_level_security_statements(
                tenant_owned_tables(Base.registry), setting=DEFAULT_TENANT_SETTING
            ):
                await conn.execute(text(statement))
    finally:
        await engine.dispose()
    await _as_admin(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON rls_referrals TO {APP_ROLE}",
        f"GRANT USAGE ON SEQUENCE rls_referrals_id_seq TO {APP_ROLE}",
    )


def _app_cell(tenant_setting: str | None = DEFAULT_TENANT_SETTING):
    url = f"postgresql+asyncpg://{APP_ROLE}:{APP_PASSWORD}@{PG_HOST}:{PG_PORT}/cells_pg"
    # One connection, so a leaked setting would be reused by the very next transaction.
    resource = postgres_resource("pg-rls", "cells_pg", pool_size=1).model_copy(update={"url": url})
    return make_cell(resources={"db": resource}, tenant_setting=tenant_setting)


@pytest.fixture
async def app():
    await _create_schema()
    pools = PoolManager({"db": DB_KIND}, require_encryption=False)
    ctx = CellContext(_app_cell(), pools, Bulkheads(acquire_timeout_seconds=5))
    for tenant in ("acme", "globex"):
        with tenant_scope(tenant):
            async with ctx.db_session() as session:
                session.add(Referral(body=f"{tenant} referral"))
                await session.commit()
    yield ctx
    await pools.close()
    await _as_admin("DROP TABLE IF EXISTS rls_referrals")


async def _bodies(ctx: CellContext, sql: str = "SELECT body FROM rls_referrals ORDER BY id"):
    async with ctx.db_session() as session:
        return (await session.execute(text(sql))).scalars().all()


async def test_raw_sql_sees_only_the_active_tenants_rows(app):
    with tenant_scope("acme"):
        assert await _bodies(app) == ["acme referral"]
    with tenant_scope("globex"):
        assert await _bodies(app) == ["globex referral"]


async def test_the_orm_still_works_under_the_policy(app):
    with tenant_scope("acme"):
        async with app.db_session() as session:
            rows = (await session.execute(select(Referral.body))).scalars().all()

    assert rows == ["acme referral"]


async def test_no_tenant_scope_matches_no_rows(app):
    assert await _bodies(app) == []


async def test_the_setting_does_not_leak_to_the_next_transaction_on_a_pooled_connection(app):
    with tenant_scope("acme"):
        await _bodies(app)

    assert await _bodies(app) == []


async def test_raw_sql_cannot_write_a_row_for_another_tenant(app):
    with tenant_scope("acme"):
        async with app.db_session() as session:
            with pytest.raises(DBAPIError, match="row-level security"):
                await session.execute(
                    text("INSERT INTO rls_referrals (tenant_id, body) VALUES ('globex', 'forged')")
                )


async def test_raw_sql_cannot_change_or_delete_another_tenants_rows(app):
    with tenant_scope("acme"):
        async with app.db_session() as session:
            updated = await session.execute(text("UPDATE rls_referrals SET body = 'x'"))
            deleted = await session.execute(text("DELETE FROM rls_referrals"))
            await session.commit()

    assert (updated.rowcount, deleted.rowcount) == (1, 1)
    with tenant_scope("globex"):
        assert await _bodies(app) == ["globex referral"]


async def test_a_cell_without_the_setting_sees_nothing_because_the_policy_matches_no_tenant(app):
    pools = PoolManager({"db": DB_KIND}, require_encryption=False)
    ctx = CellContext(_app_cell(tenant_setting=None), pools, Bulkheads(acquire_timeout_seconds=5))
    try:
        with tenant_scope("acme"):
            assert await _bodies(ctx) == []
    finally:
        await pools.close()


async def test_the_admin_role_ignores_the_policy(app):
    # The control: superusers bypass row-level security, which is why the application must not
    # connect as one and why migrations run as a different role.
    engine = create_async_engine(postgres_url("cells_pg"), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            rows = (await conn.execute(text("SELECT count(*) FROM rls_referrals"))).scalar_one()
    finally:
        await engine.dispose()

    assert rows == 2
