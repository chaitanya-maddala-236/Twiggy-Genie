from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import commerce
from app.agent import _effective_diet, _meal_intent, _parse_budget, _parse_quantity, normalize_food_terms, normalize_hinglish
from app.db import Dish, Order, OrderConfirmation, Restaurant, SessionLocal, utc_naive, utcnow
from app.mcp_server import mcp
from app.seed import initialize_catalog
from app.security import token_digest


def _chat_result(response):
    return json.loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))


def test_catalog_initialization_is_repeatable():
    first = initialize_catalog()
    second = initialize_catalog()
    assert first == second == {"restaurants": 120, "dishes": 3000}


def test_postgres_timestamps_normalize_to_utc_for_comparisons():
    offset_time = datetime(2026, 12, 22, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert utc_naive(offset_time) == datetime(2026, 12, 22, 10, 0)


def test_order_timeline_sorts_mixed_database_timestamp_forms():
    order = SimpleNamespace(
        public_id="TG-SMOKE",
        status="CANCELLED",
        restaurant=SimpleNamespace(id="R001", name="Chaat Hub 1"),
        total_rupees=100,
        eta_minutes=30,
        delivery_address="Bengaluru",
        items=[],
        events=[
            SimpleNamespace(status="CANCELLED", created_at=datetime(2026, 12, 22, 10, 1)),
            SimpleNamespace(status="PLACED", created_at=datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)),
        ],
    )
    assert [event["status"] for event in commerce._order_view(order)["timeline"]] == ["PLACED", "CANCELLED"]


def test_eval_auth_catalog_and_order_confirmation(client, user_factory):
    headers = user_factory("veg", ["peanut"], "Bengaluru", 1000)
    menu = client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    dish = next(item for item in menu.json()["dishes"] if item["eligible_for_profile"])
    added = client.post("/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1})
    assert added.status_code == 200
    preview = client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200
    order = client.post("/api/orders", headers=headers, json={"confirmation_id": preview.json()["confirmation_id"]})
    assert order.status_code == 200
    assert order.json()["status"] == "PLACED"
    replay = client.post("/api/orders", headers=headers, json={"confirmation_id": preview.json()["confirmation_id"]})
    assert replay.status_code == 200
    assert replay.json()["order_id"] == order.json()["order_id"]


def test_allergen_diet_and_user_isolation(client, user_factory):
    veg_headers = user_factory("veg", ["peanut"], "Bengaluru", 5000)
    nonveg_headers = user_factory("nonveg", [], "Bengaluru", 5000)
    menu = client.get("/api/restaurants/R001/menu", headers=veg_headers).json()["dishes"]
    unsafe = next(item for item in menu if item["veg_type"] != "veg")
    rejected = client.post("/api/cart/items", headers=veg_headers, json={"dish_id": unsafe["id"], "quantity": 1})
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "RESTRICTION_VIOLATION"
    cart_one = client.get("/api/cart", headers=veg_headers).json()
    cart_two = client.get("/api/cart", headers=nonveg_headers).json()
    assert cart_one["cart_id"] != cart_two["cart_id"]
    assert cart_two["items"] == []


def test_stale_and_expired_confirmation_are_rejected(client, user_factory):
    headers = user_factory("veg", [], "Mumbai", 5000)
    menu = client.get("/api/restaurants/R002/menu", headers=headers).json()["dishes"]
    safe_menu = [item for item in menu if item["eligible_for_profile"]]
    first, second = safe_menu[:2]
    client.post("/api/cart/items", headers=headers, json={"dish_id": first["id"], "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers).json()
    client.post("/api/cart/items", headers=headers, json={"dish_id": second["id"], "quantity": 1})
    stale = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]})
    assert stale.status_code == 400
    assert stale.json()["error"]["code"] == "CONFIRMATION_STALE"
    fresh = client.post("/api/orders/preview", headers=headers).json()
    with SessionLocal() as db:
        confirmation = db.scalar(select(OrderConfirmation).where(OrderConfirmation.id_hash == token_digest(fresh["confirmation_id"])))
        confirmation.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    expired = client.post("/api/orders", headers=headers, json={"confirmation_id": fresh["confirmation_id"]})
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"


def test_signup_login_and_http_only_cookie(client):
    payload = {"display_name": "Neon Tester", "email": "neon@example.test", "password": "safe-password-123", "city": "Delhi", "diet": "jain", "allergens": ["gluten"], "budget": 650}
    created = client.post("/api/auth/signup", json=payload)
    assert created.status_code == 200
    assert "token" not in created.json()
    assert created.cookies.get("tg_session")
    profile = client.get("/api/profile")
    assert profile.status_code == 200
    assert profile.json()["diet"] == "jain"
    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 200
    assert client.post("/api/auth/login", json={"email": payload["email"], "password": payload["password"]}).status_code == 200


def test_mcp_tool_names_are_registered():
    tools = mcp._tool_manager.list_tools()
    names = {tool.name for tool in tools}
    assert names == {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
    assert all(tool.parameters and tool.output_schema for tool in tools)


def test_mcp_requires_bearer_and_accepts_authenticated_initialize(client, user_factory):
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "twiggy-test", "version": "1.0"}}}
    assert client.post("/mcp", json=body).status_code == 401
    headers = user_factory("veg", [], "Pune", 1000)
    response = client.post("/mcp", json=body, headers={**headers, "Accept": "application/json, text/event-stream"})
    assert response.status_code in {200, 400}
    assert response.status_code == 200, response.text


def test_chat_clarifies_and_requires_confirmation(client, user_factory):
    headers = user_factory("veg", [], "Delhi", 1000)
    response = client.post("/api/chat", headers=headers, json={"message": "something nice"})
    assert response.status_code == 200
    assert "clarification" in response.text
    headers2 = user_factory("nonveg", [], "Chennai", 1000)
    response = client.post("/api/chat", headers=headers2, json={"message": "chicken biryani for two"})
    assert response.status_code == 200
    assert "confirmation_id" in response.text
    assert "place_order" not in response.text


def test_group_order_member_restrictions_and_checkout(client, user_factory):
    host = user_factory("veg", [], "Mumbai", 5000)
    member = user_factory("nonveg", ["peanut"], "Mumbai", 5000)
    created = client.post("/api/groups", headers=host, json={"title": "Team lunch"}).json()
    code = created["share_code"]
    joined = client.post(f"/api/groups/{code}/join", headers=member, json={})
    assert joined.status_code == 200
    menu = client.get("/api/restaurants/R002/menu", headers=member).json()["dishes"]
    safe = next(item for item in menu if item["eligible_for_profile"])
    added = client.post(f"/api/groups/{code}/items", headers=member, json={"dish_id": safe["id"], "quantity": 1})
    assert added.status_code == 200
    group = client.get(f"/api/groups/{code}", headers=host).json()
    assert group["member_count"] == 2
    checkout = client.post(f"/api/groups/{code}/checkout", headers=host, json={})
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["cart"]["items"]


def test_eval_profiles_cart_quantity_and_closed_restaurant(client, user_factory):
    for diet in ("veg", "jain", "eggetarian", "nonveg"):
        response = client.post("/api/eval/token", json={"diet": diet, "allergens": [], "city": "Bengaluru", "budget": 900})
        assert response.status_code == 200
        assert set(response.json()) == {"token"}

    headers = user_factory("veg", [], "Bengaluru", 3000)
    menu = client.get("/api/restaurants/R001/menu", headers=headers).json()["dishes"]
    dish = next(item for item in menu if item["eligible_for_profile"])
    added = client.post("/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1})
    assert added.status_code == 200
    changed = client.patch(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 3})
    assert changed.status_code == 200
    assert next(item for item in changed.json()["items"] if item["dish_id"] == dish["id"])["quantity"] == 3

    with SessionLocal() as db:
        restaurant = db.get(commerce.Restaurant, "R002")
        was_open = restaurant.is_open
        restaurant.is_open = False
        db.commit()
    try:
        closed_menu = client.get("/api/restaurants/R002/menu", headers=headers).json()["dishes"]
        closed_dish = next(item for item in closed_menu if item["eligible_for_profile"])
        rejected = client.post("/api/cart/items", headers=headers, json={"dish_id": closed_dish["id"], "quantity": 1})
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "RESTAURANT_CLOSED"
    finally:
        with SessionLocal() as db:
            db.get(commerce.Restaurant, "R002").is_open = was_open
            db.commit()


def test_hinglish_multiturn_order_and_preference_memory(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 3000)
    first = client.post("/api/chat", headers=headers, json={"message": "mujhe spicy paneer khana chahiye, under 500", "language": "hinglish"})
    assert first.status_code == 200
    first_result = __import__("json").loads(next(line[6:] for line in first.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert first_result["preview"]["confirmation_id"]
    assert first_result["recommendation"]["dish"]["veg_type"] == "veg"
    assert "Mujhe mila" in first_result["text"]
    assert "haan" in first_result["text"]

    changed = client.post("/api/chat", headers=headers, json={"message": "make it two", "session_id": first_result["session_id"]})
    changed_result = __import__("json").loads(next(line[6:] for line in changed.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert changed_result["cart"]["items"][0]["quantity"] == 2

    placed = client.post("/api/chat", headers=headers, json={"message": "yes", "session_id": first_result["session_id"]})
    placed_result = __import__("json").loads(next(line[6:] for line in placed.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert placed_result["order"]["status"] == "PLACED"

    usual = client.post("/api/chat", headers=headers, json={"message": "my usual", "session_id": first_result["session_id"]})
    usual_result = __import__("json").loads(next(line[6:] for line in usual.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert usual_result["preview"]["confirmation_id"]
    assert "past order" in usual_result["text"]


def test_ambiguous_preview_response_never_places_order_and_explicit_yes_does(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 3000)
    first = _chat_result(client.post("/api/chat", headers=headers, json={"message": "Order Idli Sambar under ₹500"}))
    assert first["preview"]["confirmation_id"]

    ambiguous = _chat_result(client.post("/api/chat", headers=headers, json={"message": "Looks good", "session_id": first["session_id"]}))
    assert ambiguous["order"] is None
    assert ambiguous["clarification_required"] is True
    assert "place this order" in ambiguous["text"]
    assert ambiguous["cart"]["items"]

    confirmed = _chat_result(client.post("/api/chat", headers=headers, json={"message": "Yes, place the order", "session_id": first["session_id"]}))
    assert confirmed["order"]["status"] == "PLACED"

    stale_quantity = _chat_result(client.post("/api/chat", headers=headers, json={"message": "make it two", "session_id": first["session_id"]}))
    assert stale_quantity["order"] is None
    assert stale_quantity["clarification_required"] is True
    assert stale_quantity["cart"]["items"] == []


def test_quantity_edit_requires_one_active_cart_item(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 5000)
    with SessionLocal() as db:
        restaurant = db.scalar(select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)))
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.veg_type == "veg").limit(2)).all()
        dish_ids = [dish.id for dish in dishes]
    assert len(dish_ids) == 2
    for dish_id in dish_ids:
        assert client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": 1}).status_code == 200
    before = client.get("/api/cart", headers=headers).json()

    result = _chat_result(client.post("/api/chat", headers=headers, json={"message": "make it two"}))
    after = client.get("/api/cart", headers=headers).json()
    assert result["clarification_required"] is True
    assert "more than one item" in result["text"]
    assert [(item["dish_id"], item["quantity"]) for item in after["items"]] == [(item["dish_id"], item["quantity"]) for item in before["items"]]


def test_hinglish_voice_transcript_accepts_devanagari_and_romanized_text():
    normalized = normalize_hinglish("मुझे तीखा शाकाहारी खाना चाहिए, मूंगफली नहीं, 2 प्लेट ₹300 के अंदर")
    assert "spicy vegetarian" in normalized
    assert "no peanut" in normalized
    assert _parse_budget(normalized, 500) == (300, True)
    assert "2 plate" in normalized
    assert _parse_quantity(normalized) == 2

    romanized = normalize_hinglish("mujhe bina doodh kuch teekha chahiye, do logon ke liye")
    assert "without dairy" in romanized
    assert "spicy" in romanized
    assert "for two" in romanized
    assert _meal_intent(normalize_hinglish("सुबह का नाश्ता")) == "breakfast"
    assert _meal_intent(normalize_hinglish("दोपहर का खाना")) == "lunch"
    assert _meal_intent(normalize_hinglish("raat ka khana")) == "dinner"
    assert _meal_intent("a quick break fast") == "breakfast"
    assert normalize_food_terms("idly, vadai, uppittu") == "idli, vada, upma"
    assert _effective_diet("veg biryani", "nonveg") == "veg"
    assert _effective_diet("non-veg biryani", "veg") == "veg"


@pytest.mark.parametrize(
    "message_text,expected_terms",
    [
        ("Find a South Indian breakfast under ₹300", ("dosa", "idli", "upma", "vada", "lemon rice")),
        ("Find a vegetarian lunch under ₹350", ("thali", "rice", "dal", "khichdi", "biryani", "curry", "paneer", "bowl", "salad", "paratha", "noodles")),
        ("Find a spicy vegetarian dinner under ₹500", ("biryani", "curry", "paneer", "rice", "noodles", "khichdi", "thali")),
    ],
)
def test_chat_matches_breakfast_lunch_and_dinner_menus(client, user_factory, message_text, expected_terms):
    headers = user_factory("veg", [], "Bengaluru", 800)
    response = client.post("/api/chat", headers=headers, json={"message": message_text})
    assert response.status_code == 200
    result = __import__("json").loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert result["recommendation"]
    dish_name = result["recommendation"]["dish"]["name"].lower()
    assert any(term in dish_name for term in expected_terms), dish_name


def test_regional_breakfast_alias_and_veg_dish_request_are_respected(client, user_factory):
    breakfast_headers = user_factory("veg", [], "Bengaluru", 800)
    breakfast_response = client.post("/api/chat", headers=breakfast_headers, json={"message": "idly for breakfast"})
    breakfast = __import__("json").loads(next(line[6:] for line in breakfast_response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert "idli" in breakfast["recommendation"]["dish"]["name"].lower()

    flexible_headers = user_factory("nonveg", [], "Chennai", 1000)
    dinner_response = client.post("/api/chat", headers=flexible_headers, json={"message": "veg biryani for dinner"})
    dinner = __import__("json").loads(next(line[6:] for line in dinner_response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert dinner["recommendation"]["dish"]["veg_type"] == "veg"
    assert "biryani" in dinner["recommendation"]["dish"]["name"].lower()


def test_chat_offers_distinct_dish_choices_and_can_switch_before_checkout(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 1000)
    first_response = client.post("/api/chat", headers=headers, json={"message": "idli and vada for breakfast"})
    first = __import__("json").loads(next(line[6:] for line in first_response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert first["recommendation"]["dish"]
    assert first["alternatives"]
    primary_name = first["recommendation"]["dish"]["name"].lower()
    choice_names = [option["dish"]["name"].lower() for option in first["alternatives"]]
    assert any("vada" in name and name != primary_name for name in choice_names)

    selected = first["alternatives"][0]
    switched_response = client.post("/api/chat", headers=headers, json={"message": "choose option 1 instead", "session_id": first["session_id"]})
    switched = __import__("json").loads(next(line[6:] for line in switched_response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert switched["recommendation"]["dish"]["id"] == selected["dish"]["id"]
    assert switched["preview"]["items"][0]["dish_id"] == selected["dish"]["id"]
    assert len(switched["cart"]["items"]) == 1


def test_unavailable_specific_dish_does_not_turn_into_a_random_recommendation(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 800)
    response = client.post("/api/chat", headers=headers, json={"message": "Find poha for breakfast under ₹300"})
    result = __import__("json").loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert result.get("recommendation") is None
    assert result["clarification_required"] is True
    assert "I haven't added a different item" in result["text"]


def test_chat_shows_real_menu_matches_when_restaurants_are_closed(client, user_factory, monkeypatch):
    headers = user_factory("veg", [], "Bengaluru", 500)
    monkeypatch.setattr(commerce, "restaurant_is_open", lambda restaurant, now=None: False)

    response = client.post("/api/chat", headers=headers, json={"message": "dosa"})
    result = _chat_result(response)
    assert response.status_code == 200
    assert result["catalog_options"]
    assert all(option["restaurant"]["is_open"] is False for option in result["catalog_options"])
    assert any("dosa" in option["dish"]["name"].lower() for option in result["catalog_options"])
    assert all(option["dish"]["price_rupees"] <= 500 for option in result["catalog_options"])
    assert sum(call["tool"] == "get_menu" for call in result["tool_calls"]) <= 5
    assert "closed right now" in result["text"].lower()
    assert "10:00-23:00" in result["text"]
    assert result["cart"]["items"] == []

    followup = client.post("/api/chat", headers=headers, json={
        "message": "what do you have in the options",
        "session_id": result["session_id"],
    })
    options_reply = _chat_result(followup)
    assert options_reply["catalog_options"] == result["catalog_options"]
    assert any("dosa" in option["dish"]["name"].lower() for option in options_reply["catalog_options"])
    assert options_reply["cart"]["items"] == []


def test_chat_does_not_search_a_city_that_differs_from_delivery_profile(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 800)
    response = client.post("/api/chat", headers=headers, json={"message": "Find a dosa in Mumbai"})
    result = __import__("json").loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: {") and '"session_id"' in line))
    assert result.get("recommendation") is None
    assert "delivery profile is set to Bengaluru" in result["text"]


def test_seed_counts_and_simulated_order_lifecycle(client, user_factory):
    with SessionLocal() as db:
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
        assert db.query(Restaurant.city).distinct().count() == 6
        for existing_order in db.scalars(select(Order).where(Order.status != "DELIVERED")):
            existing_order.status = "DELIVERED"
        db.commit()

    headers = user_factory("veg", [], "Mumbai", 3000)
    menu = client.get("/api/restaurants/R002/menu", headers=headers).json()["dishes"]
    dish = next(item for item in menu if item["eligible_for_profile"])
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1}).status_code == 200
    preview = client.post("/api/orders/preview", headers=headers).json()
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]}).json()
    assert placed["status"] == "PLACED"

    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.public_id == placed["order_id"]))
        order.created_at = utcnow() - timedelta(seconds=40)
        db.commit()
        for expected_status in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
            assert commerce.advance_order_lifecycle(db, step_seconds=8) == 1
            db.refresh(order)
            assert order.status == expected_status
        assert commerce.advance_order_lifecycle(db, step_seconds=8) == 0


def test_order_tracking_advances_lifecycle_without_background_worker(client, user_factory):
    headers = user_factory("veg", [], "Bengaluru", 1000)
    dish = client.get("/api/restaurants/R001/menu", headers=headers).json()["dishes"][0]
    client.post("/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1})
    preview = client.post("/api/orders/preview", headers=headers).json()
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]}).json()
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.public_id == placed["order_id"]))
        order.created_at = utcnow() - timedelta(seconds=40)
        db.commit()

    tracked = client.get(f"/api/orders/{placed['order_id']}", headers=headers)
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "ACCEPTED"
