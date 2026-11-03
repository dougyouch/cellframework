from collections.abc import Mapping
from typing import Any

from cells.context.active_tenant import CrossTenantAccessError, require_tenant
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
