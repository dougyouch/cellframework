import pytest
from pydantic import ValidationError

from tests.builders import make_cell, make_resource


def test_rejects_resource_from_another_region():
    with pytest.raises(ValidationError, match="another region"):
        make_cell(region="ca", resources={"db": make_resource(region="us")})


def test_resource_lookup_by_type():
    cell = make_cell()
    assert cell.resource("db").id == "db-1"


def test_a_cell_id_that_could_escape_a_path_is_refused():
    with pytest.raises(ValueError, match="not a safe identifier"):
        make_cell(id="../cell-2")
