"""PostgreSQL behaviour: the tenant guard through asyncpg, and DBOS state kept per cell."""

import pytest
from dbos import DBOS
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import NullPool

from cells.context.active_cell import CrossCellAccessError, active_cell_id
from cells.context.active_tenant import CrossTenantAccessError, tenant_scope
from cells.context.cell_context import CellContext
from cells.context.tenant_owned import TenantOwned
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.workflows.cell_dbos_config import cell_dbos_config
from cells.workflows.cell_enqueuer import CellEnqueuer
from cells.workflows.cell_workflows import CellWorkflows
from cells.workflows.dbos_kind import DBOS_KIND
from tests.builders import make_cell
from tests.fakes import FakeCellStore
from tests.integration.conftest import dbos_resource, postgres_resource, postgres_url

pytestmark = pytest.mark.integration


class _NullAuditor:
    async def record(self, event):
        pass


class Base(DeclarativeBase):
    pass


class Chart(TenantOwned, Base):
    __tablename__ = "charts"
    id: Mapped[int] = mapped_column(primary_key=True)
    body: Mapped[str]


@pytest.fixture
async def shared_db():
    pools = PoolManager({"db": DB_KIND}, require_encryption=False)
    cell = make_cell(resources={"db": postgres_resource("pg", "cells_pg")})
    ctx = CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=5))
    async with ctx.db_session() as session:
        await session.execute(text("DROP TABLE IF EXISTS charts"))
        await session.run_sync(lambda s: Base.metadata.create_all(s.connection()))
        await session.commit()
    yield ctx
    async with ctx.db_session() as session:
        await session.execute(text("DROP TABLE IF EXISTS charts"))
        await session.commit()
    await pools.close()


async def test_tenants_sharing_a_postgres_database_see_only_their_own_rows(shared_db):
    for tenant in ("acme", "globex"):
        with tenant_scope(tenant):
            async with shared_db.db_session() as session:
                session.add(Chart(body=f"{tenant} chart"))
                await session.commit()

    with tenant_scope("acme"):
        async with shared_db.db_session() as session:
            bodies = (await session.execute(select(Chart.body))).scalars().all()

    assert bodies == ["acme chart"]


async def test_a_forged_tenant_id_is_refused_by_postgres_flush(shared_db):
    with tenant_scope("acme"):
        async with shared_db.db_session() as session:
            session.add(Chart(body="forged", tenant_id="globex"))
            with pytest.raises(CrossTenantAccessError):
                await session.commit()


@pytest.fixture
async def worker():
    cells = {
        "cell-a": make_cell(
            id="cell-a", resources={"dbos": dbos_resource("dbos-a", "dbos_cell_a")}
        ),
        "cell-b": make_cell(
            id="cell-b", resources={"dbos": dbos_resource("dbos-b", "dbos_cell_b")}
        ),
    }
    runtime = CellRuntime(
        StoreResolver(FakeCellStore(cells)),
        PoolManager({"dbos": DBOS_KIND}, require_encryption=False),
        Bulkheads(acquire_timeout_seconds=1),
    )
    DBOS(config=cell_dbos_config("pgtest", cells["cell-a"]))
    workflows = CellWorkflows(runtime, "cell-a", _NullAuditor())
    seen: list[tuple] = []

    @workflows.workflow("pg_record")
    async def record(ctx, note):
        seen.append((ctx.cell.id, active_cell_id(), note))
        return note.upper()

    DBOS.launch()
    await DBOS.register_queue_async("pg_work")
    yield runtime, seen, record
    DBOS.destroy(destroy_registry=True)
    await runtime.close()


async def _count_workflows(database: str) -> int | None:
    engine = create_async_engine(postgres_url(database), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            if await conn.scalar(text("SELECT to_regclass('dbos.workflow_status')")) is None:
                return None
            return await conn.scalar(
                text("SELECT count(*) FROM dbos.workflow_status WHERE name = 'pg_record'")
            )
    finally:
        await engine.dispose()


async def test_a_workflow_runs_in_postgres_and_its_state_stays_in_its_cells_database(worker):
    runtime, seen, _ = worker
    context = await runtime.context_for("cell-a")

    handle = await CellEnqueuer("pg_work").enqueue(context, "pg_record", "hello", actor=None)

    assert await handle.get_result() == "HELLO"
    assert seen == [("cell-a", "cell-a", "hello")]
    assert await _count_workflows("dbos_cell_a") >= 1
    assert await _count_workflows("dbos_cell_b") is None


async def test_a_workflow_for_another_cell_is_refused_on_postgres(worker):
    _, seen, record = worker

    with pytest.raises(CrossCellAccessError):
        await record("cell-b", "stolen")

    assert seen == []


async def test_audit_events_are_stored_in_a_postgres_audit_database():
    from datetime import UTC, datetime

    from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome
    from cells.audit.audit_events_table import audit_events, metadata
    from cells.audit.database_auditor import DatabaseAuditor

    pools = PoolManager({"db": DB_KIND}, require_encryption=False)
    spec = postgres_resource("audit", "audit_pg")
    engine = await pools.client(spec)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.drop_all)
        await connection.run_sync(metadata.create_all)
    event = AuditEvent(
        at=datetime(2026, 11, 2, 12, 30, tzinfo=UTC),
        action=AuditAction.CELL_ACCESS,
        outcome=AuditOutcome.ALLOWED,
        actor="user-7",
        cell_id="cell-a",
        tenant_id="acme",
        method="GET",
        route="/patients/{patient_id}",
        detail=None,
    )

    await DatabaseAuditor(pools, spec).record(event)
    await DatabaseAuditor(pools, spec).record(event.model_copy(update={"tenant_id": "globex"}))

    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                select(audit_events.c.tenant_id, audit_events.c.at, audit_events.c.action).order_by(
                    audit_events.c.id
                )
            )
        ).all()
    await pools.close()
    assert [(r.tenant_id, r.action) for r in rows] == [
        ("acme", "cell_access"),
        ("globex", "cell_access"),
    ]
    assert rows[0].at == event.at
