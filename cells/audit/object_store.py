from pathlib import Path
from typing import Protocol


class ObjectStore(Protocol):
    """Durable storage for finished audit files: S3, GCS, a network share."""

    async def put(self, key: str, path: Path) -> None: ...
