from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select

from .db import Dish, Restaurant, SessionLocal, create_schema


DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "source" / "twiggy_genie_v1"


def seed_catalog(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    create_schema()
    with SessionLocal() as db:
        for row in restaurants:
            current = db.get(Restaurant, row["id"])
            if current is None:
                current = Restaurant(id=row["id"], name=row["name"], city=row["city"], cuisine=row["cuisine"], description=row.get("description") or "", latitude=row["lat"], longitude=row["lng"], rating=row.get("rating", 0), open_hours=row.get("open_hours", ""), is_open=bool(row.get("is_open", True)), price_band=row.get("price_band", 1))
                db.add(current)
            else:
                current.name = row["name"]
                current.city = row["city"]
                current.cuisine = row["cuisine"]
                current.description = row.get("description") or ""
                current.latitude = row["lat"]
                current.longitude = row["lng"]
                current.rating = row.get("rating", 0)
                current.open_hours = row.get("open_hours", "")
                current.is_open = bool(row.get("is_open", True))
                current.price_band = row.get("price_band", 1)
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
        db.commit()
        restaurant_count = db.scalar(select(func.count()).select_from(Restaurant)) or 0
        dish_count = db.scalar(select(func.count()).select_from(Dish)) or 0
    return {"restaurants": restaurant_count, "dishes": dish_count}


if __name__ == "__main__":
    print(seed_catalog())
