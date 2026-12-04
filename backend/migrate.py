from sqlalchemy import inspect, text

from backend.database import Base, engine


def initialize_database():
    """Add nullable fields so legacy rows remain available without guessing ownership."""
    additions = {
        "medicines": {"shop_id": "INTEGER REFERENCES shops(id)"},
        "orders": {
            "shop_id": "INTEGER REFERENCES shops(id)",
            "payment_method": "VARCHAR(20)",
            "payment_status": "VARCHAR(30)",
            "courier_payout": "VARCHAR(30)",
            "delivery_latitude": "FLOAT",
            "delivery_longitude": "FLOAT",
        },
    }
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(618502913)"))
        Base.metadata.create_all(bind=connection)
        for table, columns in additions.items():
            existing = {column["name"] for column in inspect(connection).get_columns(table)}
            for name, definition in columns.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_shop_id ON {table} (shop_id)"))
