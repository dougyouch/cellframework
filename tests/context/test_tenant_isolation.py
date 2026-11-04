import pytest
from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from cells.context.active_tenant import (
    CrossTenantAccessError,
    TenantScopeRequiredError,
    active_tenant_id,
    tenant_scope,
)
from cells.context.cell_context import CellContext
from cells.context.tenant_owned import TenantOwned
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_cell, make_resource


class Base(DeclarativeBase):
    pass


class Note(TenantOwned, Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    body: Mapped[str]


class Setting(Base):
    """Shared across tenants on purpose: no TenantOwned."""

    __tablename__ = "settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


@pytest.fixture
async def ctx(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    cell = make_cell(resources={"db": make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/t.db")})
    context = CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=1))
    async with context.db_session() as session:
        await session.run_sync(lambda s: Base.metadata.create_all(s.connection()))
        await session.commit()
    yield context
    await pools.close()


async def _add_note(ctx: CellContext, tenant: str, body: str) -> None:
    with tenant_scope(tenant):
        async with ctx.db_session() as session:
            session.add(Note(body=body))
            await session.commit()


async def _bodies(ctx: CellContext, tenant: str) -> list[str]:
    with tenant_scope(tenant):
        async with ctx.db_session() as session:
            return list((await session.execute(select(Note.body).order_by(Note.id))).scalars())


async def test_a_tenant_reads_only_its_own_rows(ctx):
    await _add_note(ctx, "acme", "acme-1")
    await _add_note(ctx, "globex", "globex-1")

    assert await _bodies(ctx, "acme") == ["acme-1"]
    assert await _bodies(ctx, "globex") == ["globex-1"]


async def test_a_new_row_is_stamped_with_the_active_tenant(ctx):
    await _add_note(ctx, "acme", "stamped")

    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            assert (await session.scalars(select(Note.tenant_id))).all() == ["acme"]


async def test_looking_up_another_tenants_row_by_key_finds_nothing(ctx):
    await _add_note(ctx, "acme", "private")

    with tenant_scope("globex"):
        async with ctx.db_session() as session:
            assert await session.get(Note, 1) is None


async def test_bulk_update_and_delete_only_touch_the_active_tenants_rows(ctx):
    await _add_note(ctx, "acme", "keep")
    await _add_note(ctx, "globex", "mine")

    with tenant_scope("globex"):
        async with ctx.db_session() as session:
            await session.execute(update(Note).values(body="changed"))
            await session.execute(delete(Note).where(Note.body == "keep"))
            await session.commit()

    assert await _bodies(ctx, "acme") == ["keep"]
    assert await _bodies(ctx, "globex") == ["changed"]


async def test_a_tenant_table_cannot_be_queried_without_a_tenant(ctx):
    async with ctx.db_session() as session:
        with pytest.raises(TenantScopeRequiredError):
            await session.execute(select(Note))


async def test_a_row_for_another_tenant_is_refused_at_flush(ctx):
    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            session.add(Note(body="forged", tenant_id="globex"))
            with pytest.raises(CrossTenantAccessError) as error:
                await session.commit()

    assert (error.value.active_tenant_id, error.value.requested_tenant_id) == ("acme", "globex")


async def test_retagging_a_loaded_row_to_another_tenant_is_refused(ctx):
    await _add_note(ctx, "acme", "mine")

    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            note = (await session.execute(select(Note))).scalar_one()
            note.tenant_id = "globex"
            with pytest.raises(CrossTenantAccessError):
                await session.commit()


async def test_writing_a_tenant_row_without_a_tenant_is_refused(ctx):
    async with ctx.db_session() as session:
        session.add(Note(body="orphan", tenant_id="acme"))
        with pytest.raises(TenantScopeRequiredError):
            await session.commit()


async def test_bulk_insert_is_refused_because_it_skips_the_row_check(ctx):
    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            with pytest.raises(TenantScopeRequiredError, match="session.add"):
                await session.execute(insert(Note), [{"body": "x", "tenant_id": "globex"}])


async def test_tables_that_are_not_tenant_owned_are_unaffected(ctx):
    async with ctx.db_session() as session:
        session.add(Setting(name="shared"))
        await session.commit()

    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            assert (await session.scalars(select(Setting.name))).all() == ["shared"]


async def test_raw_sql_is_not_covered_by_the_guard(ctx):
    await _add_note(ctx, "acme", "raw")

    with tenant_scope("globex"):
        async with ctx.db_session() as session:
            rows = (await session.execute(text("SELECT body FROM notes"))).all()

    assert rows == [("raw",)]


def test_a_tenant_scope_cannot_be_switched_but_can_be_reentered():
    assert active_tenant_id() is None
    with tenant_scope("acme"):
        with tenant_scope("acme"):
            assert active_tenant_id() == "acme"
        with pytest.raises(CrossTenantAccessError):
            with tenant_scope("globex"):
                pass
        assert active_tenant_id() == "acme"
    assert active_tenant_id() is None


async def test_editing_your_own_row_is_allowed(ctx):
    await _add_note(ctx, "acme", "before")

    with tenant_scope("acme"):
        async with ctx.db_session() as session:
            note = (await session.execute(select(Note))).scalar_one()
            note.body = "after"
            await session.commit()

    assert await _bodies(ctx, "acme") == ["after"]


@pytest.fixture
async def reporting_ctx(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    resources = {
        "db": make_resource(id="primary", url=f"sqlite+aiosqlite:///{tmp_path}/primary.db"),
        "reporting": make_resource(
            id="reporting", url=f"sqlite+aiosqlite:///{tmp_path}/reporting.db"
        ),
    }
    context = CellContext(
        make_cell(resources=resources), pools, Bulkheads(acquire_timeout_seconds=1)
    )
    async with context.db_session("reporting") as session:
        await session.run_sync(lambda s: Base.metadata.create_all(s.connection()))
        await session.commit()
    yield context
    await pools.close()


async def test_a_second_database_applies_the_tenant_guard(reporting_ctx):
    with tenant_scope("acme"):
        async with reporting_ctx.db_session("reporting") as session:
            session.add(Note(body="acme-report"))
            await session.commit()

    with tenant_scope("globex"):
        async with reporting_ctx.db_session("reporting") as session:
            assert (await session.scalars(select(Note.body))).all() == []
            session.add(Note(body="forged", tenant_id="acme"))
            with pytest.raises(CrossTenantAccessError):
                await session.commit()

    async with reporting_ctx.db_session("reporting") as session:
        with pytest.raises(TenantScopeRequiredError):
            await session.execute(select(Note))
