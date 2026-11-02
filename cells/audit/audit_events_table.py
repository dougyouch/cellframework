from sqlalchemy import BigInteger, Column, DateTime, Index, Integer, MetaData, String, Table, Text

metadata = MetaData()

audit_events = Table(
    "audit_events",
    metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("action", String(64), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("actor", String(128)),
    Column("cell_id", String(64)),
    Column("tenant_id", String(64)),
    Column("method", String(16), nullable=False),
    Column("route", String(512), nullable=False),
    Column("detail", Text),
    Index("ix_audit_events_tenant_at", "tenant_id", "at"),
)
