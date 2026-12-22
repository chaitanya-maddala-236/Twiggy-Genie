from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy import create_engine, inspect, text

from app import commerce
from app.db import Cart, Dish, Restaurant, SessionLocal
from app.security import resolve_token


@pytest.mark.parametrize(("raw", "expected"), [
    ("peanuts", "peanut"), ("tree nuts", "tree_nut"), ("milk", "dairy"),
    ("prawns", "shellfish"), ("soya", "soy"), ("wheat", "gluten"),
])
def test_allergen_aliases_are_canonical(raw, expected):
    assert commerce.normalize_allergen(raw) == expected


def test_jain_profile_requires_vegetarian_type_and_jain_flag():
    profile = SimpleNamespace(diet="jain", allergens=[])
    egg_dish = SimpleNamespace(veg_type="egg", jain_friendly=True, allergens=[])
    non_jain_veg = SimpleNamespace(veg_type="veg", jain_friendly=False, allergens=[])
    suitable_veg = SimpleNamespace(veg_type="veg", jain_friendly=True, allergens=[])
    assert commerce.dish_eligibility(profile, egg_dish) == (False, ["diet"])
    assert commerce.dish_eligibility(profile, non_jain_veg) == (False, ["diet"])
    assert commerce.dish_eligibility(profile, suitable_veg) == (True, [])


def test_missing_allergen_metadata_fails_closed_for_profile_allergy():
    profile = SimpleNamespace(diet="veg", allergens=["peanuts"])
    dish = SimpleNamespace(veg_type="veg", jain_friendly=False, allergens=None)
    assert commerce.dish_eligibility(profile, dish) == (False, ["allergen_info_unknown"])


def test_ordinary_ingredient_preference_is_separate_from_allergy_risk():
    from app.agent import _candidate_is_allowed, _requested_allergen_constraints

    exclusions, strict = _requested_allergen_constraints("I don't like peanuts but I enjoy eggs")
    assert exclusions == {"peanut"}
    assert strict == set()
    allergy_exclusions, allergy_risks = _requested_allergen_constraints("I'm allergic to peanuts but I like eggs")
    assert allergy_exclusions == {"peanut"}
    assert allergy_risks == {"peanut"}
    profile = SimpleNamespace(diet="veg", allergens=[])
    unknown = SimpleNamespace(veg_type="veg", jain_friendly=False, allergens=None)
    assert _candidate_is_allowed(profile, unknown, "veg", exclusions, strict)
    assert not _candidate_is_allowed(profile, unknown, "veg", allergy_exclusions, allergy_risks)


def test_open_hours_include_overnight_window_and_exclude_closed_boundary():
    restaurant = SimpleNamespace(is_open=True, open_hours="18:00-02:00")
    assert commerce.restaurant_is_open(restaurant, datetime.fromisoformat("2026-01-01T23:59:00+05:30"))
    assert commerce.restaurant_is_open(restaurant, datetime.fromisoformat("2026-01-01T01:59:00+05:30"))
    assert not commerce.restaurant_is_open(restaurant, datetime.fromisoformat("2026-01-01T02:00:00+05:30"))
    restaurant.is_open = False
    assert not commerce.restaurant_is_open(restaurant, datetime.fromisoformat("2026-01-01T23:00:00+05:30"))


def test_high_value_preview_requires_server_side_approval_and_profile_snapshot(client, user_factory):
    headers = user_factory("veg", [], "Mumbai", 5000)
    token = headers["Authorization"].split(" ", 1)[1]
    dish_id = "D1382"  # Veg Thali (Coastal), ₹706, from the supplied dataset.
    with SessionLocal() as db:
        user = resolve_token(db, token)
        assert user is not None
        dish = db.get(Dish, dish_id)
        assert dish is not None
        restaurant = db.get(Restaurant, dish.restaurant_id)
        assert restaurant is not None
        prior_open_hours = restaurant.open_hours
        prior_is_open = restaurant.is_open
        try:
            restaurant.open_hours = ""
            restaurant.is_open = True
            db.commit()
            added = commerce.add_to_cart(db, user.id, dish_id, 3)
            assert added["total_rupees"] == 2118
            with pytest.raises(commerce.CommerceError) as required:
                commerce.preview_order(db, user.id)
            assert required.value.code == "HIGH_VALUE_APPROVAL_REQUIRED"
            preview = commerce.preview_order(db, user.id, high_value_approved=True)
            assert preview["requires_high_value_confirmation"] is True
            assert preview["payment_mode"] == "NOT_CHARGED"
            assert preview["fulfillment_mode"] == "SIMULATED"
            user.profile.address = "Updated delivery location"
            db.commit()
            with pytest.raises(commerce.CommerceError) as stale:
                commerce.place_order(db, user.id, preview["confirmation_id"])
            assert stale.value.code == "CONFIRMATION_STALE"
        finally:
            restaurant.open_hours = prior_open_hours
            restaurant.is_open = prior_is_open
            db.commit()


def test_catalog_price_change_rejects_cart_preview(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 2000)
    token = headers["Authorization"].split(" ", 1)[1]
    with SessionLocal() as db:
        user = resolve_token(db, token)
        assert user is not None
        dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R001", Dish.veg_type == "veg"))
        assert dish is not None
        original_price = dish.price_rupees
        restaurant = dish.restaurant
        original_hours = restaurant.open_hours
        try:
            restaurant.open_hours = ""
            db.commit()
            commerce.add_to_cart(db, user.id, dish.id, 1)
            dish.price_rupees += 1
            db.commit()
            with pytest.raises(commerce.CommerceError) as changed:
                commerce.preview_order(db, user.id)
            assert changed.value.code == "PRICE_CHANGED"
        finally:
            dish.price_rupees = original_price
            restaurant.open_hours = original_hours
            db.commit()


def test_first_party_agent_calls_the_authenticated_mcp_protocol(client, user_factory, monkeypatch):
    import app.mcp_client as mcp_client

    headers = user_factory("veg", [], "Bengaluru", 500)
    called = []
    real_call_tool = mcp_client.call_tool

    def observed(name, arguments):
        called.append(name)
        return real_call_tool(name, arguments)

    monkeypatch.setattr(mcp_client, "call_tool", observed)
    response = client.post("/api/chat", headers=headers, json={"message": "show me my cart"})
    assert response.status_code == 200, response.text
    assert "view_cart" in called
    events = response.text
    assert f'"mcp_calls": {len(called)}' in events


def test_all_eight_mcp_tools_publish_input_and_output_schemas():
    from app.mcp_server import mcp

    tools = {tool.name: tool for tool in mcp._tool_manager.list_tools()}
    assert set(tools) == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }
    for tool in tools.values():
        assert tool.parameters.get("type") == "object"
        assert tool.output_schema and tool.output_schema.get("type") == "object"
    assert tools["preview_order"].parameters["properties"]["high_value_approved"]["type"] == "boolean"
    assert "eta_location_source" in tools["view_cart"].output_schema["properties"]


def test_additive_order_idempotency_migration_is_repeatable():
    from app.migrations import apply_additive_migrations

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE orders (id VARCHAR(36) PRIMARY KEY)"))
            assert apply_additive_migrations(connection) == ["orders.confirmation_id_hash"]
            assert apply_additive_migrations(connection) == []
            names = {index["name"] for index in inspect(connection).get_indexes("orders")}
            assert "uq_orders_confirmation_id_hash" in names
    finally:
        engine.dispose()


def test_optimistic_cart_revision_rejects_a_stale_concurrent_writer(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 500)
    with SessionLocal() as auth_db:
        user = resolve_token(auth_db, headers["Authorization"].split(" ", 1)[1])
        assert user is not None
        user_id = user.id
    # Close the resolver session before opening two independent transactions.
    first = SessionLocal()
    second = SessionLocal()
    try:
        first_cart = first.scalar(select(Cart).where(Cart.user_id == user_id, Cart.status == "ACTIVE"))
        if first_cart is None:
            first_cart = Cart(user_id=user_id, budget_limit_rupees=500)
            first.add(first_cart)
            first.commit()
        second_cart = second.get(Cart, first_cart.id)
        first_cart.revision += 1
        first.commit()
        second_cart.revision += 1
        with pytest.raises(commerce.CommerceError) as stale:
            commerce._commit_cart_mutation(second)
        assert stale.value.code == "CART_STALE"
    finally:
        first.close()
        second.close()


def test_mcp_cart_quantity_edits_use_the_registered_tool(client, user_factory):
    from app.mcp_client import call_tool, mcp_bearer_token

    headers = user_factory("veg", [], "Bengaluru", 2000)
    token = headers["Authorization"].split(" ", 1)[1]
    restaurants = client.get("/api/restaurants", headers=headers).json()["restaurants"]
    menu = client.get(f"/api/restaurants/{restaurants[0]['id']}/menu", headers=headers).json()["dishes"]
    dish = next(row for row in menu if row["eligible_for_profile"] and row["price_rupees"] * 2 <= 2000)
    context = mcp_bearer_token.set(token)
    try:
        call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
        updated = call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 2, "operation": "set"})
        assert updated["items"][0]["quantity"] == 2
        cleared = call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 0, "operation": "set"})
        assert cleared["items"] == []
    finally:
        mcp_bearer_token.reset(context)
