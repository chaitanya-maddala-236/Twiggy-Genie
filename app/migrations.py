"""Small, additive schema upgrades for databases created before Alembic.

Keep this module idempotent. New installations get current metadata from
SQLAlchemy, while existing Neon/SQLite databases receive compatible additions.
"""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection


def apply_additive_migrations(connection: Connection) -> list[str]:
    applied: list[str] = []
    inspector = inspect(connection)
    if "orders" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("orders")}
        if "confirmation_id_hash" not in columns:
            connection.execute(text("ALTER TABLE orders ADD COLUMN confirmation_id_hash VARCHAR(64) NULL"))
            applied.append("orders.confirmation_id_hash")
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_confirmation_id_hash "
            "ON orders (confirmation_id_hash)"
        ))
    return applied
