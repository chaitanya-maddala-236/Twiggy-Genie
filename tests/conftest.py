import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("DATABASE_URL", f"sqlite:///{ROOT / 'test-twiggy.db'}")
os.environ.setdefault("ORDER_CONFIRMATION_TTL_SECONDS", "300")

import pytest
from fastapi.testclient import TestClient

from app import commerce
from app.db import Base, SessionLocal, engine
from app.main import app
from app.seed import seed_catalog
from datetime import datetime
from zoneinfo import ZoneInfo


@pytest.fixture(autouse=True)
def freeze_restaurant_clock(monkeypatch):
    actual = commerce.restaurant_is_open
    deterministic_lunch = datetime(2026, 6, 15, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(
        commerce,
        "restaurant_is_open",
        lambda restaurant, now=None: actual(restaurant, now or deterministic_lunch),
    )


@pytest.fixture(scope="session")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_catalog()
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def user_factory(client):
    def create(diet="veg", allergens=None, city="Bengaluru", budget=1000):
        response = client.post("/api/eval/token", json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}
    return create
