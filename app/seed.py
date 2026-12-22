from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .db import Dish, Restaurant, SessionLocal, create_schema, engine
from .migrations import apply_additive_migrations


DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "source" / "twiggy_genie_v1"
# Serializes first-start schema creation and catalog seeding across Vercel
# instances. Transaction-scoped locks release automatically on commit/rollback.
_STARTUP_LOCK_ID = 0x54574947


def _dataset(data_dir: Path) -> tuple[list[dict], list[dict]]:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


def _lock_startup(db: Session) -> None:
    if engine.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _STARTUP_LOCK_ID})


def _upsert_catalog(db: Session, restaurants: list[dict], dishes: list[dict]) -> dict[str, int]:
    # The advisory lock makes the read-then-write sequence safe for concurrent
    # serverless cold starts. Updating existing rows also repairs partial seeds.
    for row in restaurants:
        current = db.get(Restaurant, row["id"])
        values = {
            "name": row["name"],
            "city": row["city"],
            "cuisine": row["cuisine"],
            "description": row.get("description") or "",
            "latitude": row["lat"],
            "longitude": row["lng"],
            "rating": row.get("rating", 0),
            "open_hours": row.get("open_hours", ""),
            "is_open": bool(row.get("is_open", True)),
            "price_band": row.get("price_band", 1),
        }
        if current is None:
            db.add(Restaurant(id=row["id"], **values))
        else:
            for key, value in values.items():
                setattr(current, key, value)

    db.flush()
    for row in dishes:
        current = db.get(Dish, row["id"])
        values = {
            "restaurant_id": row["restaurant_id"],
            "name": row["name"],
            "veg_type": row.get("veg_type", "veg"),
            "jain_friendly": bool(row.get("jain_friendly", False)),
            "spice_level": int(row.get("spice_level", 1)),
            "allergens": row.get("allergens") if "allergens" in row else None,
            "price_rupees": int(row["price"]),
            "prep_minutes": int(row.get("prep_minutes", 15)),
            "rating": float(row.get("rating", 0)),
        }
        if current is None:
            db.add(Dish(id=row["id"], **values))
        else:
            for key, value in values.items():
                setattr(current, key, value)

    db.flush()
    return {
        "restaurants": db.scalar(select(func.count()).select_from(Restaurant)) or 0,
        "dishes": db.scalar(select(func.count()).select_from(Dish)) or 0,
    }


def initialize_catalog(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Create schema and seed an incomplete catalog under one startup lock."""
    restaurants, dishes = _dataset(data_dir)
    with SessionLocal() as db:
        _lock_startup(db)
        create_schema(bind=db.connection())
        apply_additive_migrations(db.connection())
        counts = {
            "restaurants": db.scalar(select(func.count()).select_from(Restaurant)) or 0,
            "dishes": db.scalar(select(func.count()).select_from(Dish)) or 0,
        }
        if counts["restaurants"] < len(restaurants) or counts["dishes"] < len(dishes):
            counts = _upsert_catalog(db, restaurants, dishes)
        db.commit()
        return counts


def seed_catalog(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Idempotently refresh the bundled catalog for CLI and local use."""
    restaurants, dishes = _dataset(data_dir)
    with SessionLocal() as db:
        _lock_startup(db)
        create_schema(bind=db.connection())
        apply_additive_migrations(db.connection())
        counts = _upsert_catalog(db, restaurants, dishes)
        db.commit()
        return counts


if __name__ == "__main__":
    print(seed_catalog())
