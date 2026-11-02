from typing import Any

from dbos import EnqueueOptions

from cells.context.cell_context import CellContext


class CellEnqueuer:
    """Puts work on a cell's own DBOS queue from the web fleet.

    The workflow runs in the worker for that cell's system database, with the cell id as its
    first argument and as a workflow attribute so it can be found and audited by cell.
    `actor` is the user the work is for. The worker records it in the workflow's audit event.
    """

    def __init__(self, queue_name: str):
        self._queue_name = queue_name

    async def enqueue(
        self, context: CellContext, workflow_name: str, *args: Any, actor: str | None
    ) -> Any:
        client = await context.client("dbos")
        options = EnqueueOptions(
            workflow_name=workflow_name,
            queue_name=self._queue_name,
            attributes={"cell_id": context.cell.id},
        )
        if actor is not None:
            options["authenticated_user"] = actor
        return await client.enqueue_async(options, context.cell.id, *args)
