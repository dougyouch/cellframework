from typing import Any


class _FakeIndices:
    def __init__(self, calls: list[tuple[str, dict]]):
        self._calls = calls

    async def put_alias(self, **kwargs: Any) -> None:
        self._calls.append(("put_alias", kwargs))

    async def delete_alias(self, **kwargs: Any) -> None:
        self._calls.append(("delete_alias", kwargs))


class FakeSearchClient:
    """Records each call; `documents` answers `get` by id."""

    def __init__(self, documents: dict[str, dict] | None = None):
        self.calls: list[tuple[str, dict]] = []
        self.documents = documents or {}
        self.indices = _FakeIndices(self.calls)

    async def search(self, **kwargs: Any) -> dict:
        self.calls.append(("search", kwargs))
        return {"hits": {"hits": []}}

    async def count(self, **kwargs: Any) -> dict:
        self.calls.append(("count", kwargs))
        return {"count": 0}

    async def index(self, **kwargs: Any) -> dict:
        self.calls.append(("index", kwargs))
        return {"result": "created"}

    async def get(self, **kwargs: Any) -> dict:
        self.calls.append(("get", kwargs))
        return {"_id": kwargs["id"], "_source": self.documents[kwargs["id"]]}

    async def delete(self, **kwargs: Any) -> dict:
        self.calls.append(("delete", kwargs))
        return {"result": "deleted"}
