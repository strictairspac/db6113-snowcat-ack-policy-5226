from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, Table

from .base import metadata


archives = Table(
    "archives", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("case_id", ForeignKey("cases.id"), nullable=False, unique=True),
    Column("digest", String(64), nullable=False, index=True),
    Column("storage_key", String(255), nullable=False),
    Column("status", String(16), nullable=False, default="archiving", index=True),
    Column("attempts", Integer, nullable=False, default=1),
    Column("size", BigInteger, nullable=True),
    Column("last_error", String(320), nullable=True),
    Column("created_at", BigInteger, nullable=False),
    Column("updated_at", BigInteger, nullable=False),
    Column("archived_at", BigInteger, nullable=True),
)
