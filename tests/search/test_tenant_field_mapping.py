from cells.search.tenant_field_mapping import tenant_field_mapping


def test_the_tenant_field_is_a_keyword():
    assert tenant_field_mapping() == {"tenant_id": {"type": "keyword"}}


def test_a_custom_field_name_is_used():
    assert tenant_field_mapping("owner") == {"owner": {"type": "keyword"}}
