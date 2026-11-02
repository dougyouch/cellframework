import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from cells.audit.audit_events_table import audit_events, metadata
from cells.audit.composite_auditor import CompositeAuditor
from cells.audit.database_auditor import DatabaseAuditor
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.audit.builders import make_event
from tests.builders import make_resource


@pytest.fixture
async def audit_db(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    spec = make_resource(id="audit", url=f"sqlite+aiosqlite:///{tmp_path}/audit.db")
    engine: AsyncEngine = await pools.client(spec)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield pools, spec, engine
    await pools.close()


async def test_each_event_becomes_one_row_in_the_audit_database(audit_db):
    pools, spec, engine = audit_db

    await DatabaseAuditor(pools, spec).record(make_event(detail="why"))
    await DatabaseAuditor(pools, spec).record(make_event(tenant_id=None, actor=None))

    async with engine.connect() as connection:
        rows = (await connection.execute(select(audit_events).order_by(audit_events.c.id))).all()
    assert [(r.action, r.outcome, r.tenant_id, r.actor, r.route, r.detail) for r in rows] == [
        ("cell_access", "allowed", "acme", "user-7", "/patients/{patient_id}", "why"),
        ("cell_access", "allowed", None, None, "/patients/{patient_id}", None),
    ]


class _Recorder:
    def __init__(self, name, log, fail=False):
        self.name, self.log, self.fail = name, log, fail

    async def record(self, event):
        self.log.append(self.name)
        if self.fail:
            raise ConnectionError(self.name)


async def test_the_composite_records_with_every_auditor_in_order():
    log: list[str] = []

    await CompositeAuditor([_Recorder("db", log), _Recorder("file", log)]).record(make_event())

    assert log == ["db", "file"]


async def test_the_composite_stops_and_raises_when_one_auditor_fails():
    log: list[str] = []
    composite = CompositeAuditor([_Recorder("db", log, fail=True), _Recorder("file", log)])

    with pytest.raises(ConnectionError):
        await composite.record(make_event())

    assert log == ["db"]
