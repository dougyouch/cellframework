from tests.builders import make_cell, make_resource

SECRET_URL = "mysql+aiomysql://root:hunter2@db.internal/phi"


def test_repr_hides_the_connection_url_and_options():
    spec = make_resource(url=SECRET_URL, options={"password": "hunter2", "pool_size": 2})

    assert "hunter2" not in repr(spec)
    assert "db.internal" not in repr(spec)


def test_a_cells_repr_does_not_leak_its_resources_credentials():
    cell = make_cell(resources={"db": make_resource(url=SECRET_URL)})

    assert "hunter2" not in repr(cell)
    assert "hunter2" not in str(cell)


def test_the_url_is_still_available_to_the_code_that_connects():
    assert make_resource(url=SECRET_URL).url == SECRET_URL
