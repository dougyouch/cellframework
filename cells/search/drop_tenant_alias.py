from typing import Any

from cells.search.tenant_alias_name import tenant_alias_name


async def drop_tenant_alias(client: Any, index: str, tenant_id: str) -> None:
    """Remove a tenant's alias. The documents stay in `index`; deleting them is a separate step."""
    await client.indices.delete_alias(index=index, name=tenant_alias_name(index, tenant_id))
