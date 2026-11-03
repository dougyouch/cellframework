from typing import Any


class _FakeIndices:
    def __init__(self, calls: list[tuple[str, dict]]):
        self._calls = calls

    async def put_alias(self, **kwargs: Any) -> None:
        self._calls.append(("put_alias", kwargs))

    async def delete_alias(self, **kwargs: Any) -> None:
        self._calls.append(("delete_alias", kwargs))


class FakeSearchClient:
    """Records each call. `documents` answers `get` by id, `pages` answer search then scroll,
    and `bulk_response` answers `bulk`."""

    def __init__(
        self,
        documents: dict[str, dict] | None = None,
        pages: list[list[dict]] | None = None,
        bulk_response: dict | None = None,
    ):
        self.calls: list[tuple[str, dict]] = []
        self.documents = documents or {}
        self.pages = list(pages or [])
        self.bulk_response = bulk_response or {"errors": False, "items": []}
        self.indices = _FakeIndices(self.calls)

    async def search(self, **kwargs: Any) -> dict:
        self.calls.append(("search", kwargs))
        return self._page("scroll-1")

    async def scroll(self, **kwargs: Any) -> dict:
        self.calls.append(("scroll", kwargs))
        return self._page(f"scroll-{len(self.calls)}")

    async def clear_scroll(self, **kwargs: Any) -> None:
        self.calls.append(("clear_scroll", kwargs))

    async def bulk(self, **kwargs: Any) -> dict:
        self.calls.append(("bulk", kwargs))
        return self.bulk_response

    async def update(self, **kwargs: Any) -> dict:
        self.calls.append(("update", kwargs))
        return {"result": "updated"}

    async def delete_by_query(self, **kwargs: Any) -> dict:
        self.calls.append(("delete_by_query", kwargs))
        return {"deleted": 0}

    def _page(self, scroll_id: str) -> dict:
        hits = self.pages.pop(0) if self.pages else []
        return {"_scroll_id": scroll_id, "hits": {"hits": hits}}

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
