from __future__ import annotations

import json

from sqlalchemy import select

from app import commerce
from app.db import Dish, Restaurant, SessionLocal
from app.groq_agent import handle_groq_chat
from app.security import resolve_token
import app.groq_agent as groq_agent


def _tool_call(name: str, arguments: dict, call_id: str = "call-1") -> dict:
    return {"role": "assistant", "content": None, "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}


def test_groq_tool_caller_previews_then_waits_for_yes(client, user_factory, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    headers = user_factory("veg", [], "Bengaluru", 1000)
    with SessionLocal() as db:
        user = resolve_token(db, headers["Authorization"].split(" ", 1)[1])
        restaurant = db.scalar(select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)))
        dish = db.scalar(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.veg_type == "veg"))
        assert user and restaurant and dish
        user_id = user.id
        restaurant_id = restaurant.id
        dish_id = dish.id
        dish_name = dish.name

    responses = iter([
        _tool_call("search_restaurants", {"city": "Bengaluru", "cuisine": None, "min_rating": None, "max_eta_minutes": None, "max_total": None, "open_now": True, "limit": 10}),
        _tool_call("get_menu", {"restaurant_id": restaurant_id, "query": dish_name, "max_price": None, "min_spice_level": None, "max_spice_level": None, "limit": 20}, "call-2"),
        _tool_call("add_to_cart", {"dish_id": dish_id, "quantity": 1, "max_total": 1000}, "call-3"),
        _tool_call("preview_order", {}, "call-4"),
        {"role": "assistant", "content": f"I added {dish_name}. Review your cart preview and reply yes to place it."},
    ])
    monkeypatch.setattr(groq_agent, "_request_groq", lambda *args, **kwargs: next(responses))
    with SessionLocal() as db:
        result = handle_groq_chat(db, user_id, f"Order {dish_name}")
        assert result and result["preview"]
        assert result["order"] is None
        assert [call["tool"] for call in result["tool_calls"]] == ["search_restaurants", "get_menu", "add_to_cart", "preview_order"]
        session_id = result["session_id"]

        ambiguous = handle_groq_chat(db, user_id, "looks good", session_id=session_id)
        assert ambiguous["order"] is None
        assert ambiguous["clarification_required"] is True
        assert "place this order" in ambiguous["text"]

        responses = iter([
            _tool_call("add_to_cart", {"dish_id": dish_id, "quantity": 2, "max_total": 1000}),
            _tool_call("preview_order", {}, "call-2"),
            {"role": "assistant", "content": "Updated the cart."},
        ])
        monkeypatch.setattr(groq_agent, "_request_groq", lambda *args, **kwargs: next(responses))
        updated = handle_groq_chat(db, user_id, "make it two", session_id=session_id)
        assert updated["preview"]
        assert updated["cart"]["items"][0]["quantity"] == 2

        # A fresh explicit yes consumes the server-held confirmation token.
        placed = handle_groq_chat(db, user_id, "yes, place the order", session_id=session_id)
        assert placed["order"] is not None
        assert placed["order"]["status"] == "PLACED"


def test_request_level_allergen_guard_blocks_groq_tool_call(client, user_factory, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    headers = user_factory("veg", [], "Bengaluru", 1000)
    with SessionLocal() as db:
        user = resolve_token(db, headers["Authorization"].split(" ", 1)[1])
        dish = db.scalar(select(Dish).join(Restaurant).where(Restaurant.city == "Bengaluru", Dish.veg_type == "veg"))
        assert user and dish
        user_id = user.id
        dish_id = dish.id
        dish_name = dish.name
        dish.allergens = ["peanut"]
        db.commit()
        responses = iter([
            _tool_call("get_menu", {"restaurant_id": dish.restaurant_id, "query": dish_name, "max_price": None, "min_spice_level": None, "max_spice_level": None, "limit": 20}),
            _tool_call("add_to_cart", {"dish_id": dish_id, "quantity": 1, "max_total": 1000}, "call-2"),
            {"role": "assistant", "content": "I could not add that dish because it may contain peanuts."},
        ])
        monkeypatch.setattr(groq_agent, "_request_groq", lambda *args, **kwargs: next(responses))
        result = handle_groq_chat(db, user_id, f"Order {dish_name}, no peanuts please")
        assert result
        blocked = next(call for call in result["tool_calls"] if call["status"] == "blocked")
        assert "allergen" in blocked["detail"]
        assert result["cart"]["items"] == []
