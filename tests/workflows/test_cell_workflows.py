import pytest
from dbos import DBOS

from cells.audit.audit_event import AuditAction, AuditOutcome
from cells.context.active_cell import CrossCellAccessError, active_cell_id
from cells.context.cell_scope import current_cell
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import InsecureTransportError, PoolManager
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.workflows.cell_dbos_config import cell_dbos_config
from cells.workflows.cell_enqueuer import CellEnqueuer
from cells.workflows.cell_workflows import CellWorkflows
from cells.workflows.dbos_kind import DBOS_KIND
from tests.builders import make_cell, make_resource
from tests.fakes import FakeCellStore


class RecordingAuditor:
    def __init__(self):
        self.events = []

    async def record(self, event):
        self.events.append(event)


def _cell(tmp_path, cell_id: str):
    return make_cell(
        id=cell_id,
        resources={
            "db": make_resource(id=f"db-{cell_id}"),
            "dbos": make_resource(
                id=f"dbos-{cell_id}",
                type="dbos",
                url=f"sqlite:///{tmp_path}/{cell_id}-dbos.sqlite",
                options={"pool_size": 2},
            ),
        },
    )


@pytest.fixture
async def worker(tmp_path):
    """A running DBOS worker for cell-1, with cell-2 existing but served by another process."""
    cells = {name: _cell(tmp_path, name) for name in ("cell-1", "cell-2")}
    runtime = CellRuntime(
        StoreResolver(FakeCellStore(cells)),
        PoolManager({"db": DB_KIND, "dbos": DBOS_KIND}),
        Bulkheads(acquire_timeout_seconds=1),
    )
    auditor = RecordingAuditor()
    DBOS(config=cell_dbos_config("test", cells["cell-1"]))
    workflows = CellWorkflows(runtime, "cell-1", auditor)
    seen: list[tuple] = []

    @workflows.workflow("record")
    async def record(ctx, note):
        seen.append((ctx.cell.id, current_cell().cell.id, active_cell_id(), note))
        return note.upper()

    DBOS.launch()
    await DBOS.register_queue_async("work")
    yield runtime, seen, record, auditor
    DBOS.destroy(destroy_registry=True)
    await runtime.close()


async def test_a_queued_workflow_runs_inside_its_cells_scope(worker):
    runtime, seen, _, _ = worker
    context = await runtime.context_for("cell-1")

    handle = await CellEnqueuer("work").enqueue(context, "record", "hello", actor=None)

    assert await handle.get_result() == "HELLO"
    assert seen == [("cell-1", "cell-1", "cell-1", "hello")]


async def test_the_workflow_is_tagged_with_its_cell(worker):
    runtime, _, _, _ = worker
    context = await runtime.context_for("cell-1")

    handle = await CellEnqueuer("work").enqueue(context, "record", "tagged", actor=None)
    await handle.get_result()

    client = await context.client("dbos")
    status = await client.retrieve_workflow_async(handle.get_workflow_id())
    assert (await status.get_status()).attributes == {"cell_id": "cell-1"}


async def test_a_workflow_for_another_cell_is_refused(worker):
    runtime, seen, record, auditor = worker

    with pytest.raises(CrossCellAccessError) as error:
        await record("cell-2", "stolen")

    assert (error.value.active_cell_id, error.value.requested_cell_id) == ("cell-1", "cell-2")
    assert seen == []


def test_a_workers_system_database_comes_from_its_own_cell(tmp_path):
    config = cell_dbos_config("billing", _cell(tmp_path, "cell-2"))

    assert config["name"] == "billing-cell-2"
    assert config["system_database_url"].endswith("cell-2-dbos.sqlite")
    assert config["sys_db_pool_size"] == 2


async def test_an_unencrypted_postgres_system_database_is_refused(tmp_path):
    plaintext = make_resource(
        id="dbos-pg",
        type="dbos",
        url="postgresql://u:p@db.example/dbos",
        options={"pool_size": 2},
    )
    pools = PoolManager({"dbos": DBOS_KIND})

    with pytest.raises(InsecureTransportError):
        await pools.client(plaintext)


async def test_a_run_is_recorded_with_the_user_it_was_enqueued_for(worker):
    runtime, _, _, auditor = worker
    context = await runtime.context_for("cell-1")

    handle = await CellEnqueuer("work").enqueue(context, "record", "hi", actor="user-7")
    await handle.get_result()

    [event] = auditor.events
    assert (event.action, event.outcome, event.actor, event.cell_id) == (
        AuditAction.WORKFLOW_RUN,
        AuditOutcome.ALLOWED,
        "user-7",
        "cell-1",
    )
    assert (event.method, event.route) == ("WORKFLOW", "record")


async def test_a_refused_cross_cell_run_is_recorded_as_blocked(worker):
    _, _, record, auditor = worker

    with pytest.raises(CrossCellAccessError):
        await record("cell-2", "stolen")

    [event] = auditor.events
    assert (event.action, event.outcome, event.cell_id, event.detail) == (
        AuditAction.CROSS_CELL_ACCESS,
        AuditOutcome.BLOCKED,
        "cell-2",
        "scoped_to=cell-1",
    )


async def test_a_workflow_does_not_start_when_its_run_cannot_be_recorded(worker):
    _, seen, record, auditor = worker

    async def failing(event):
        raise ConnectionError("audit sink is down")

    auditor.record = failing

    with pytest.raises(ConnectionError):
        await record("cell-1", "hello")

    assert seen == []
