import functools
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from dbos import DBOS

from cells.audit.audit_event import AuditAction, AuditEvent, AuditOutcome
from cells.audit.cell_auditor import CellAuditor
from cells.audit.clock import utc_now
from cells.context.active_cell import CrossCellAccessError
from cells.context.cell_context import CellContext
from cells.context.cell_scope import cell_scope
from cells.runtime import CellRuntime

CellWorkflow = Callable[..., Awaitable[Any]]

WORKFLOW_METHOD = "WORKFLOW"


class CellWorkflows:
    """Registers DBOS workflows for the one cell this worker process serves.

    Each workflow is called with the cell id first. A workflow re-run after a crash starts
    outside any request, so the cell is resolved again from that stored id, checked against
    the cell this worker serves, and entered as a `cell_scope` before the function runs.
    The function receives the `CellContext` as its first argument.

    Every run, and every refused attempt to run for another cell, is sent to `auditor` before
    the function starts. The actor is the user the work was enqueued for (`CellEnqueuer`),
    and a recovered run is recorded again. If the auditor fails, the workflow fails.

    DBOS stores workflow arguments and results in the cell's system database. Pass ids and
    read the records inside the workflow, so the stored state holds no patient data.
    """

    def __init__(
        self,
        runtime: CellRuntime,
        cell_id: str,
        auditor: CellAuditor,
        clock: Callable[[], datetime] = utc_now,
    ):
        self._runtime = runtime
        self._cell_id = cell_id
        self._auditor = auditor
        self._clock = clock

    def workflow(self, name: str) -> Callable[[CellWorkflow], CellWorkflow]:
        """Register under an explicit `name`, which is what callers enqueue.

        DBOS would otherwise register the qualified function name, so moving or renaming a
        function would strand work already queued under the old one.
        """

        def register(fn: CellWorkflow) -> CellWorkflow:
            @functools.wraps(fn)
            async def run(cell_id: str, *args: Any, **kwargs: Any) -> Any:
                return await self._run_in_cell(name, fn, cell_id, *args, **kwargs)

            return DBOS.workflow(name=name)(run)

        return register

    async def _run_in_cell(
        self, name: str, fn: CellWorkflow, cell_id: str, *args: Any, **kwargs: Any
    ) -> Any:
        if cell_id != self._cell_id:
            await self._record(
                name,
                AuditAction.CROSS_CELL_ACCESS,
                AuditOutcome.BLOCKED,
                cell_id,
                f"scoped_to={self._cell_id}",
            )
            raise CrossCellAccessError(self._cell_id, cell_id)
        await self._record(name, AuditAction.WORKFLOW_RUN, AuditOutcome.ALLOWED, cell_id, None)
        context: CellContext = await self._runtime.context_for(cell_id)
        with cell_scope(context):
            return await fn(context, *args, **kwargs)

    async def _record(
        self,
        name: str,
        action: AuditAction,
        outcome: AuditOutcome,
        cell_id: str,
        detail: str | None,
    ) -> None:
        await self._auditor.record(
            AuditEvent(
                at=self._clock(),
                action=action,
                outcome=outcome,
                actor=DBOS.authenticated_user,
                cell_id=cell_id,
                tenant_id=None,
                method=WORKFLOW_METHOD,
                route=name,
                detail=detail,
            )
        )
