from sqlalchemy import Table
from sqlalchemy.orm import registry

from cells.context.tenant_owned import TenantOwned


def tenant_owned_tables(models: registry) -> list[Table]:
    """The tables of every `TenantOwned` model in `models`, ordered by name."""
    tables = {
        mapper.local_table.name: mapper.local_table
        for mapper in models.mappers
        if issubclass(mapper.class_, TenantOwned)
    }
    return [tables[name] for name in sorted(tables)]
