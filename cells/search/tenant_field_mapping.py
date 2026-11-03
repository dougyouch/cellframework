TENANT_FIELD = "tenant_id"


def tenant_field_mapping(tenant_field: str = TENANT_FIELD) -> dict:
    """The mapping property the tenant field must have: `keyword`, so the alias filter is exact.

    Under the default dynamic mapping the field is analyzed text, and an id such as `acme-health`
    is split into tokens that an exact `term` filter never matches.
    """
    return {tenant_field: {"type": "keyword"}}
