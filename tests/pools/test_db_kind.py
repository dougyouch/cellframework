import pytest

from cells.pools.db_kind import DB_KIND
from tests.builders import make_resource


@pytest.mark.parametrize(
    "url",
    [
        "sqlite+aiosqlite:///cells.db",
        "mysql+aiomysql://u:p@db.example/app?ssl_ca=/etc/ca.pem",
        "postgresql+asyncpg://u:p@db.example/app?ssl=require",
        "postgresql+asyncpg://u:p@db.example/app?sslmode=verify-full",
    ],
)
def test_urls_that_are_local_or_ask_for_tls_are_encrypted(url):
    assert DB_KIND.is_encrypted(make_resource(url=url))


@pytest.mark.parametrize(
    "url",
    [
        "mysql+aiomysql://u:p@db.example/app",
        "mysql+aiomysql://u:p@db.example/app?charset=utf8mb4",
        "postgresql+asyncpg://u:p@db.example/app?ssl=false",
        "postgresql+asyncpg://u:p@db.example/app?sslmode=prefer",
        "postgresql+asyncpg://u:p@db.example/app?sslmode=disable",
    ],
)
def test_urls_with_no_tls_or_a_tls_opt_out_are_not(url):
    assert not DB_KIND.is_encrypted(make_resource(url=url))
