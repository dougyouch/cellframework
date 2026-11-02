from pathlib import PurePosixPath

from cells.audit.audit_event import AuditEvent
from cells.tenancy.identifier import ensure_safe_identifier
from cells.tenancy.namespaced import namespaced_path

UNSCOPED = "unscoped"


def audit_path(event: AuditEvent, instance_id: str) -> PurePosixPath:
    """Where an event's file lives: the tenant's folder, then the day, then this instance.

    `tenant_id=acme/date=2026-11-02/audit-task-7.jsonl`. Events that name no tenant (an
    unknown cell, a rejected caller) go under `unscoped/`. The instance id keeps tasks that
    share a bucket from overwriting each other's files.
    """
    name = f"audit-{ensure_safe_identifier('instance', instance_id)}.jsonl"
    day = f"date={event.at.date().isoformat()}"
    if event.tenant_id is None:
        return PurePosixPath(UNSCOPED, day, name)
    return namespaced_path(event.tenant_id) / day / name
