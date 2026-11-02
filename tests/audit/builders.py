from datetime import UTC, datetime
from typing import Any

from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome


def make_event(**overrides: Any) -> AuditEvent:
    fields: dict[str, Any] = {
        "at": datetime(2026, 11, 2, 12, 30, tzinfo=UTC),
        "action": AuditAction.CELL_ACCESS,
        "outcome": AuditOutcome.ALLOWED,
        "actor": "user-7",
        "cell_id": "cell-1",
        "tenant_id": "acme",
        "method": "GET",
        "route": "/patients/{patient_id}",
        "detail": None,
    }
    return AuditEvent(**{**fields, **overrides})
