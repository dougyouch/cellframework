import pytest
from pydantic import ValidationError

from tests.builders import make_cell, make_resource


def test_rejects_resource_from_another_region():
    with pytest.raises(ValidationError, match="another region"):
        make_cell(region="ca", resources={"db": make_resource(region="us")})


def test_resource_lookup_by_type():
    cell = make_cell()
    assert cell.resource("db").id == "db-1"
