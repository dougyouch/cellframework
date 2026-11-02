from typing import Protocol

from cells.audit.audit_event import AuditEvent


class CellAuditor(Protocol):
    """Where audit events go: a log stream, a queue, an append-only store.

    `record` is awaited before the request proceeds, and an error from it fails the request.
    An access that cannot be recorded should not happen. Make it durable and fast, or hand off
    to something that is.
    """

    async def record(self, event: AuditEvent) -> None: ...
