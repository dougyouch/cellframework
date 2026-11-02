import json
import logging
from datetime import UTC, datetime

from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome
from cells.audit.logging_auditor import LoggingAuditor


async def test_each_event_is_one_json_line_on_the_audit_logger(caplog):
    event = AuditEvent(
        at=datetime(2026, 11, 2, 12, 0, tzinfo=UTC),
        action=AuditAction.CELL_ACCESS,
        outcome=AuditOutcome.ALLOWED,
        actor="user-7",
        cell_id="cell-1",
        tenant_id="acme",
        method="GET",
        route="/patients/{patient_id}",
        detail=None,
    )

    with caplog.at_level(logging.INFO, logger="cells.audit"):
        await LoggingAuditor().record(event)

    [record] = [r for r in caplog.records if r.name == "cells.audit"]
    assert json.loads(record.getMessage()) == {
        "at": "2026-11-02T12:00:00Z",
        "action": "cell_access",
        "outcome": "allowed",
        "actor": "user-7",
        "cell_id": "cell-1",
        "tenant_id": "acme",
        "method": "GET",
        "route": "/patients/{patient_id}",
        "detail": None,
    }
