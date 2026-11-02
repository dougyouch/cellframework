import pytest

from cells.tenancy.identifier import UnsafeIdentifierError, ensure_safe_identifier


@pytest.mark.parametrize(
    "value", ["acme", "cell-1", "t_9", "a.b", "0f8fad5b-d9cb-469f-a165-70867728950e", "x" * 64]
)
def test_ordinary_ids_are_accepted(value):
    assert ensure_safe_identifier("tenant", value) == value


@pytest.mark.parametrize(
    "value",
    ["", "../other", "a/b", "a:b", "a b", "a..b", ".hidden", "-lead", "x" * 65, "a\nb", "ténant"],
)
def test_ids_that_could_escape_a_key_or_folder_are_refused(value):
    with pytest.raises(UnsafeIdentifierError) as error:
        ensure_safe_identifier("tenant", value)

    assert error.value.kind == "tenant"
