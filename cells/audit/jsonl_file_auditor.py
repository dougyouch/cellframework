import asyncio
import os
from pathlib import Path

from cells.audit.audit_event import AuditEvent
from cells.audit.audit_path import audit_path


class JsonlFileAuditor:
    """Appends each event as one JSON line to a file under `root`, laid out by tenant and day.

    Each write is flushed to disk before `record` returns. Pair it with `AuditArchiver` to
    move finished days to durable storage.
    """

    def __init__(self, root: Path, instance_id: str):
        self._root = root
        self._instance_id = instance_id

    async def record(self, event: AuditEvent) -> None:
        await asyncio.to_thread(self._append, event)

    def _append(self, event: AuditEvent) -> None:
        path = self._root / audit_path(event, self._instance_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(event.model_dump_json() + "\n")
            file.flush()
            os.fsync(file.fileno())
