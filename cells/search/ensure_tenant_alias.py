from typing import Any

from cells.search.tenant_alias_name import tenant_alias_name
from cells.search.tenant_field_mapping import TENANT_FIELD


async def ensure_tenant_alias(
    client: Any,
    index: str,
    tenant_id: str,
    *,
    routing: bool,
    tenant_field: str = TENANT_FIELD,
) -> str:
    """Create, or update, the alias that shows one tenant's documents of `index`.

    Searches through the alias are filtered to the tenant by Elasticsearch itself. This is an
    admin step, run when a tenant is provisioned, so it takes the tenant explicitly. With
    `routing` the tenant's documents also go to one shard, which keeps its searches off the
    others; then every document must be written through the alias so routing agrees.
    """
    alias = tenant_alias_name(index, tenant_id)
    await client.indices.put_alias(
        index=index,
        name=alias,
        filter={"term": {tenant_field: tenant_id}},
        routing=tenant_id if routing else None,
    )
    return alias
