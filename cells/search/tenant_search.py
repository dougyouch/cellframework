from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Any

from cells.context.active_tenant import CrossTenantAccessError, require_tenant
from cells.search.bulk_items_failed_error import BulkItemsFailedError
from cells.search.tenant_alias_name import tenant_alias_name
from cells.search.tenant_field_mapping import TENANT_FIELD
from cells.tenancy.namespaced import namespaced_key


class TenantSearch:
    """An Elasticsearch client for one index that can only reach the active tenant's alias.

    Every call goes to `<index>.<tenant>` (see `ensure_tenant_alias`), so the cluster applies
    the tenant filter and the caller cannot name another index. Filtered aliases only filter
    searches, so the rest is done here: documents are stamped with the tenant and given ids
    that include it (`tenant:<id>:<doc id>`, so two tenants' id `1` never collide), writes
    require an existing alias instead of creating a stray index, and a document read by id is
    checked against the tenant. Ids in search hits keep the prefix.

    Updates take a partial document and never a script, so nothing can rewrite the tenant
    field, and there is no update-by-query for the same reason. Queries are built by your code:
    a client-supplied query could still reach other tenants' documents through a `terms`
    lookup or `more_like_this` naming another index, which no alias filter prevents.

    The raw client from `CellContext.client("es")` is unfiltered; use it only on an admin path.
    """

    def __init__(self, client: Any, index: str, tenant_field: str = TENANT_FIELD):
        self._client = client
        self._index = index
        self._tenant_field = tenant_field

    async def search(self, **options: Any) -> Any:
        return await self._client.search(index=self._alias(), **options)

    async def count(self, **options: Any) -> Any:
        return await self._client.count(index=self._alias(), **options)

    async def index_document(
        self, document: Mapping[str, Any], *, doc_id: str | None = None, **options: Any
    ) -> Any:
        tenant_id = self._tenant()
        self._ensure_owned_by(document, tenant_id)
        return await self._client.index(
            index=self._alias(),
            id=self._document_id(tenant_id, doc_id),
            document={**document, self._tenant_field: tenant_id},
            require_alias=True,
            **options,
        )

    async def get_document(self, doc_id: str, **options: Any) -> Any:
        tenant_id = self._tenant()
        response = await self._client.get(
            index=self._alias(), id=self._document_id(tenant_id, doc_id), **options
        )
        owner = response["_source"].get(self._tenant_field)
        if owner != tenant_id:
            raise CrossTenantAccessError(tenant_id, str(owner))
        return response

    async def delete_document(self, doc_id: str, **options: Any) -> Any:
        tenant_id = self._tenant()
        return await self._client.delete(
            index=self._alias(), id=self._document_id(tenant_id, doc_id), **options
        )

    async def update_document(
        self,
        doc_id: str,
        changes: Mapping[str, Any],
        *,
        doc_as_upsert: bool = False,
        refresh: bool | str | None = None,
        retry_on_conflict: int | None = None,
    ) -> Any:
        tenant_id = self._tenant()
        self._ensure_owned_by(changes, tenant_id)
        return await self._client.update(
            index=self._alias(),
            id=self._document_id(tenant_id, doc_id),
            doc={**changes, self._tenant_field: tenant_id},
            doc_as_upsert=doc_as_upsert,
            refresh=refresh,
            retry_on_conflict=retry_on_conflict,
            require_alias=True,
        )

    async def bulk_index(
        self, documents: Iterable[tuple[str | None, Mapping[str, Any]]], **options: Any
    ) -> Any:
        """Index many `(doc_id, document)` pairs in one request; raises if any item is rejected.

        Every document is checked before anything is sent, so a document naming another tenant
        stops the whole batch. Split large batches yourself; Elasticsearch limits request size.
        """
        tenant_id = self._tenant()
        operations = [
            part
            for doc_id, document in documents
            for part in self._index_operation(tenant_id, doc_id, document)
        ]
        response = await self._client.bulk(
            index=self._alias(), operations=operations, require_alias=True, **options
        )
        if response["errors"]:
            raise BulkItemsFailedError(_rejected_items(response))
        return response

    async def delete_by_query(self, *, query: Mapping[str, Any], **options: Any) -> Any:
        """Delete the tenant's documents that match `query`. Use `match_all` to remove them all."""
        return await self._client.delete_by_query(index=self._alias(), query=query, **options)

    async def scan(
        self,
        *,
        query: Mapping[str, Any] | None = None,
        size: int = 1000,
        keep_alive: str = "1m",
        **options: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        """Every matching hit of the tenant's alias, `size` at a time, for exports and jobs.

        The scroll id stays inside this method and the scroll is cleared when iteration ends or
        is abandoned, so no id that could be passed around reaches the caller. For a page a user
        asks for, use `search` with `from_`/`size` or `search_after` instead.
        """
        response = await self._client.search(
            index=self._alias(), query=query, size=size, scroll=keep_alive, **options
        )
        scroll_id = response["_scroll_id"]
        try:
            while hits := response["hits"]["hits"]:
                for hit in hits:
                    yield hit
                response = await self._client.scroll(scroll_id=scroll_id, scroll=keep_alive)
                scroll_id = response["_scroll_id"]
        finally:
            await self._client.clear_scroll(scroll_id=scroll_id)

    def _index_operation(
        self, tenant_id: str, doc_id: str | None, document: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._ensure_owned_by(document, tenant_id)
        action = {} if doc_id is None else {"_id": self._document_id(tenant_id, doc_id)}
        return {"index": action}, {**document, self._tenant_field: tenant_id}

    def _tenant(self) -> str:
        return require_tenant(f"search index {self._index!r}")

    def _alias(self) -> str:
        return tenant_alias_name(self._index, self._tenant())

    def _document_id(self, tenant_id: str, doc_id: str | None) -> str | None:
        return None if doc_id is None else namespaced_key(tenant_id, doc_id)

    def _ensure_owned_by(self, document: Mapping[str, Any], tenant_id: str) -> None:
        claimed = document.get(self._tenant_field, tenant_id)
        if claimed != tenant_id:
            raise CrossTenantAccessError(tenant_id, str(claimed))


def _rejected_items(response: Any) -> list[dict[str, Any]]:
    return [
        item for item in response["items"] if any("error" in result for result in item.values())
    ]
