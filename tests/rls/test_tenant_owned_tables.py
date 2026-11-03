from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from cells.context.tenant_owned import TenantOwned
from cells.rls.tenant_owned_tables import tenant_owned_tables


class Base(DeclarativeBase):
    pass


class Visit(TenantOwned, Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)


class Allergy(TenantOwned, Base):
    __tablename__ = "allergies"
    id: Mapped[int] = mapped_column(primary_key=True)


class Region(Base):
    """Shared reference data: no tenant."""

    __tablename__ = "regions"
    id: Mapped[int] = mapped_column(primary_key=True)


def test_only_tenant_owned_tables_are_returned_ordered_by_name():
    tables = tenant_owned_tables(Base.registry)

    assert [table.name for table in tables] == ["allergies", "visits"]
