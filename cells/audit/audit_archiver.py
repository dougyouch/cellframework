import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from cells.audit.object_store import ObjectStore

logger = logging.getLogger(__name__)


def _today() -> date:
    return datetime.now(UTC).date()


class AuditArchiver:
    """Moves finished days of `JsonlFileAuditor` files into an `ObjectStore`.

    Run `archive_finished_days` on a schedule. A file is deleted only after its upload
    succeeds, and today's files are left alone because they are still being written.
    A failed upload is logged and retried on the next run, so nothing is lost.
    """

    def __init__(self, root: Path, store: ObjectStore, today: Callable[[], date] = _today):
        self._root = root
        self._store = store
        self._today = today

    async def archive_finished_days(self) -> int:
        archived = 0
        for path in sorted(self._root.rglob("audit-*.jsonl")):
            if self._is_finished(path):
                archived += await self._archive(path)
        return archived

    def _is_finished(self, path: Path) -> bool:
        day = next(part for part in path.parts if part.startswith("date="))
        return date.fromisoformat(day.removeprefix("date=")) < self._today()

    async def _archive(self, path: Path) -> int:
        key = path.relative_to(self._root).as_posix()
        try:
            await self._store.put(key, path)
        except Exception:
            logger.exception("failed archiving audit file %s", key)
            return 0
        path.unlink()
        return 1
