from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from cells.audit.audit_event import AuditEvent
from cells.audit.audit_events_table import audit_events
from cells.model.resource_spec import ResourceSpec
from cells.pools.pool_manager import PoolManager


class DatabaseAuditor:
    """Inserts one row per event into `audit_events` in a database of your choosing.

    The database is a `ResourceSpec` of its own, usually separate from any cell's data so that
    a cell's credentials cannot reach its own trail. Create the table from
    `cells.audit.audit_events_table.metadata`, and grant the application `INSERT` only.
    """

    def __init__(self, pools: PoolManager, resource: ResourceSpec):
        self._pools = pools
        self._resource = resource

    async def record(self, event: AuditEvent) -> None:
        engine: AsyncEngine = await self._pools.client(self._resource)
        async with engine.begin() as connection:
            await connection.execute(insert(audit_events).values(**event.model_dump(mode="python")))
