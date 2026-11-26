import logging

from sqlalchemy import inspect, text

from src.models import archives, cases, runs  # noqa: F401  Register tables.
from src.models.base import metadata

logger = logging.getLogger(__name__)


_ADD_COLUMNS = {
    "cases": {
        "script_digest": "VARCHAR(64)",
        "archived_at": "BIGINT",
    },
    "runs": {
        "script_digest": "VARCHAR(64)",
    },
}


def upgrade(connection):
    # Create new tables registered on metadata (notably archives).
    metadata.create_all(connection)

    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())
    if "cases" in existing_tables:
        case_columns = {column["name"]: column for column in inspector.get_columns("cases")}
        payload_column = case_columns.get("payload")
        if payload_column is not None and not payload_column.get("nullable", True):
            if connection.dialect.name == "postgresql":
                connection.execute(text("ALTER TABLE cases ALTER COLUMN payload DROP NOT NULL"))
            elif connection.dialect.name in {"mysql", "mariadb"}:
                connection.execute(text("ALTER TABLE cases MODIFY COLUMN payload JSON NULL"))

    for table_name, columns in _ADD_COLUMNS.items():
        if table_name not in existing_tables:
            continue
        present = {column["name"] for column in inspector.get_columns(table_name)}
        for column_name, column_type in columns.items():
            if column_name in present:
                continue
            # Additive migration only.  The declared metadata remains the
            # source of truth for fresh databases.
            connection.execute(text(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
            ))
