from typing import Protocol

from fastapi import Request


class CellKeyExtractor(Protocol):
    """Reads the key that selects a cell from a request. None means the request has none."""

    def __call__(self, request: Request) -> str | None: ...
