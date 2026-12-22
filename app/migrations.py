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

    if "carts" in inspector.get_table_names():
        index_name = "uq_carts_one_active_per_user"
        indexes = {index["name"] for index in inspector.get_indexes("carts")}
        if index_name not in indexes:
            duplicates = connection.execute(text(
                "SELECT user_id FROM carts WHERE status = 'ACTIVE' "
                "GROUP BY user_id HAVING COUNT(*) > 1 LIMIT 1"
            )).first()
            if duplicates:
                raise RuntimeError(
                    "Multiple active carts exist for one user. Resolve duplicate carts before adding the active-cart uniqueness index."
                )
            connection.execute(text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
                "ON carts (user_id) WHERE status = 'ACTIVE'"
            ))
            applied.append("carts.uq_carts_one_active_per_user")
    return applied
