from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import Request

from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome
from cells.audit.cell_auditor import CellAuditor
from cells.web.key_extractor import CellKeyExtractor


def _now() -> datetime:
    return datetime.now(UTC)


class RequestAuditor:
    """Turns a request and a decision into an `AuditEvent` and hands it to the auditor."""

    def __init__(
        self,
        auditor: CellAuditor,
        actor: CellKeyExtractor,
        clock: Callable[[], datetime] = _now,
    ):
        self._auditor = auditor
        self._actor = actor
        self._clock = clock

    async def record(
        self,
        request: Request,
        action: AuditAction,
        outcome: AuditOutcome,
        cell_id: str | None = None,
        tenant_id: str | None = None,
        detail: str | None = None,
    ) -> None:
        await self._auditor.record(
            AuditEvent(
                at=self._clock(),
                action=action,
                outcome=outcome,
                actor=self._actor(request),
                cell_id=cell_id,
                tenant_id=tenant_id,
                method=request.method,
                route=self._route(request),
                detail=detail,
            )
        )

    def _route(self, request: Request) -> str:
        route = request.scope.get("route")
        return route.path if route is not None else "unmatched"
