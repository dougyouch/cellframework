from datetime import UTC, datetime

import httpx
import pytest
from fastapi import Depends, FastAPI, Request

from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome
from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.dependencies import get_cell_context
from cells.web.install import install_cells
from cells.web.install_audit import install_audit
from cells.web.install_tenants import install_tenants
from cells.web.request_auditor import RequestAuditor
from cells.web.state_key import StateKey
from cells.web.tenant_dependencies import get_tenant_context
from tests.builders import make_cell, make_resource
from tests.fakes import FakeCellStore

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)


class RecordingAuditor:
    def __init__(self):
        self.events: list[AuditEvent] = []
        self.fail = False

    async def record(self, event: AuditEvent) -> None:
        if self.fail:
            raise ConnectionError("audit sink is down")
        self.events.append(event)


@pytest.fixture
def auditor():
    return RecordingAuditor()


@pytest.fixture
async def client(tmp_path, auditor):
    store = FakeCellStore(
        {
            "cell-1": make_cell(
                resources={"db": make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/a.db")}
            ),
            "cell-2": make_cell(
                id="cell-2",
                resources={
                    "db": make_resource(id="db-2", url=f"sqlite+aiosqlite:///{tmp_path}/b.db")
                },
            ),
        }
    )
    runtime = CellRuntime(
        StoreResolver(store), PoolManager({"db": DB_KIND}), Bulkheads(acquire_timeout_seconds=1)
    )
    app = FastAPI()
    install_cells(app, runtime, StateKey("cell_id"), ClaimMatchesCell("token_cell"))
    install_tenants(app, StateKey("tenant_id"))
    install_audit(app, auditor, StateKey("user_id"))
    app.state.request_auditor = RequestAuditor(auditor, StateKey("user_id"), clock=lambda: NOW)

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        for header, attr in (
            ("x-cell", "cell_id"),
            ("x-token-cell", "token_cell"),
            ("x-user", "user_id"),
            ("x-tenant", "tenant_id"),
        ):
            if value := request.headers.get(header):
                setattr(request.state, attr, value)
        return await call_next(request)

    @app.get("/patients/{patient_id}")
    async def patient(patient_id: str, ctx: CellContext = Depends(get_cell_context)):
        return {"ok": True}

    @app.get("/visits/{visit_id}")
    async def visit(visit_id: str, ctx: CellContext = Depends(get_tenant_context)):
        return {"ok": True}

    @app.get("/cross")
    async def cross(request: Request, ctx: CellContext = Depends(get_cell_context)):
        other = await request.app.state.cell_runtime.context_for("cell-2")
        async with other.db_session():
            return {}

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c
    await runtime.close()


def _headers(**extra: str) -> dict[str, str]:
    return {"x-cell": "cell-1", "x-token-cell": "cell-1", "x-user": "user-7", **extra}


async def test_a_permitted_request_records_who_reached_which_cell(client, auditor):
    await client.get("/patients/12345?ssn=000", headers=_headers())

    [event] = auditor.events
    assert event == AuditEvent(
        at=NOW,
        action=AuditAction.CELL_ACCESS,
        outcome=AuditOutcome.ALLOWED,
        actor="user-7",
        cell_id="cell-1",
        tenant_id=None,
        method="GET",
        route="/patients/{patient_id}",
        detail=None,
    )


async def test_the_trail_never_holds_the_concrete_path_or_query(client, auditor):
    await client.get("/patients/12345?ssn=000", headers=_headers())

    assert "12345" not in auditor.events[0].model_dump_json()
    assert "000" not in auditor.events[0].model_dump_json()


async def test_a_tenant_request_records_the_tenant_too(client, auditor):
    await client.get("/visits/9", headers=_headers(**{"x-tenant": "acme"}))

    assert [(e.action, e.cell_id, e.tenant_id) for e in auditor.events] == [
        (AuditAction.CELL_ACCESS, "cell-1", None),
        (AuditAction.TENANT_ACCESS, "cell-1", "acme"),
    ]


async def test_a_forbidden_caller_is_recorded_as_denied(client, auditor):
    response = await client.get("/patients/1", headers=_headers(**{"x-token-cell": "cell-2"}))

    [event] = auditor.events
    assert response.status_code == 403
    assert (event.action, event.outcome, event.cell_id, event.actor) == (
        AuditAction.CELL_FORBIDDEN,
        AuditOutcome.DENIED,
        "cell-1",
        "user-7",
    )
    assert event.detail == "claimed_cell=cell-2"


async def test_an_unknown_cell_is_recorded_as_denied(client, auditor):
    await client.get("/patients/1", headers=_headers(**{"x-cell": "ghost"}))

    [event] = auditor.events
    assert (event.action, event.outcome, event.cell_id, event.detail) == (
        AuditAction.CELL_NOT_FOUND,
        AuditOutcome.DENIED,
        None,
        "key=ghost",
    )


async def test_a_blocked_cross_cell_attempt_is_recorded_after_the_access(client, auditor):
    await client.get("/cross", headers=_headers())

    assert [(e.action, e.outcome, e.cell_id) for e in auditor.events] == [
        (AuditAction.CELL_ACCESS, AuditOutcome.ALLOWED, "cell-1"),
        (AuditAction.CROSS_CELL_ACCESS, AuditOutcome.BLOCKED, "cell-2"),
    ]
    assert auditor.events[1].detail == "scoped_to=cell-1"


async def test_a_request_is_refused_when_the_access_cannot_be_recorded(client, auditor):
    auditor.fail = True

    response = await client.get("/patients/1", headers=_headers())

    assert response.status_code == 500
    assert auditor.events == []


async def test_an_unmatched_route_is_recorded_as_such():
    auditor = RecordingAuditor()
    app = FastAPI()
    request = Request({"type": "http", "method": "GET", "path": "/nope", "headers": [], "app": app})
    app.state.request_auditor = RequestAuditor(auditor, lambda r: None, clock=lambda: NOW)

    await app.state.request_auditor.record(request, AuditAction.CELL_NOT_FOUND, AuditOutcome.DENIED)

    assert auditor.events[0].route == "unmatched"
