import pytest
from starlette.requests import Request

from cells.web.cell_authorizer import CellForbiddenError
from cells.web.claim_matches_cell import ClaimMatchesCell
from tests.builders import make_cell


def _request(claimed_cell: str | None) -> Request:
    request = Request({"type": "http", "headers": [], "path": "/", "query_string": b""})
    if claimed_cell is not None:
        request.state.token_cell = claimed_cell
    return request


def test_allows_a_caller_whose_claim_names_the_cell():
    ClaimMatchesCell("token_cell")(_request("cell-1"), make_cell(id="cell-1"))


def test_refuses_a_caller_whose_claim_names_another_cell():
    with pytest.raises(CellForbiddenError) as raised:
        ClaimMatchesCell("token_cell")(_request("cell-2"), make_cell(id="cell-1"))

    assert (raised.value.cell_id, raised.value.claimed_cell_id) == ("cell-1", "cell-2")


def test_refuses_a_caller_with_no_claim():
    with pytest.raises(CellForbiddenError):
        ClaimMatchesCell("token_cell")(_request(None), make_cell(id="cell-1"))
