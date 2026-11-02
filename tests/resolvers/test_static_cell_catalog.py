from cells.resolvers.static_cell_catalog import StaticCellCatalog
from tests.builders import make_cell


async def test_lists_the_cells_it_was_given():
    cells = [make_cell(id="a"), make_cell(id="b")]

    assert list(await StaticCellCatalog(cells).list_cells()) == cells
