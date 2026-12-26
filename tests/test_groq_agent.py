from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app import commerce
from app.db import Dish, Restaurant, SessionLocal
from app.groq_agent import handle_groq_chat
from app.security import resolve_token
import app.groq_agent as groq_agent
from app.llm_provider import GroqProvider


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


def test_groq_closed_restaurant_search_returns_seeded_menu_options(client, user_factory, monkeypatch):
    headers = user_factory("veg", [], "Bengaluru", 500)
    monkeypatch.setattr(commerce, "restaurant_is_open", lambda restaurant, now=None: False)
    monkeypatch.setattr(groq_agent, "_request_groq", lambda *args, **kwargs: pytest.fail("Closed catalog response should use verified menu data directly"))
    with SessionLocal() as db:
        user = resolve_token(db, headers["Authorization"].split(" ", 1)[1])
        assert user
        result = handle_groq_chat(db, user.id, "dosa", provider=object())
        assert result["catalog_options"]
        assert any("dosa" in option["dish"]["name"].lower() for option in result["catalog_options"])
        assert all(option["restaurant"]["is_open"] is False for option in result["catalog_options"])
        assert sum(call["tool"] == "get_menu" for call in result["tool_calls"]) <= 5
        assert result["cart"]["items"] == []

        followup = handle_groq_chat(db, user.id, "what do you have in the options", session_id=result["session_id"], provider=object())
        assert followup["catalog_options"] == result["catalog_options"]
        assert "closed right now" in followup["text"].lower()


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


def test_groq_provider_records_usage_without_logging_or_exposing_credentials(monkeypatch):
    class Response:
        status_code = 200
        def json(self):
            return {
                "model": "openai/gpt-oss-20b",
                "choices": [{"message": {"role": "assistant", "content": "Hello"}}],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 35,
                    "prompt_tokens_details": {"cached_tokens": 20},
                },
            }

    monkeypatch.setattr("app.llm_provider.httpx.post", lambda *args, **kwargs: Response())
    provider = GroqProvider("test-placeholder-do-not-use")
    assert provider.generate_response([{"role": "user", "content": "hi"}])["content"] == "Hello"
    usage = provider.usage_snapshot()
    assert usage == {
        "provider": "groq",
        "model": "openai/gpt-oss-20b",
        "configured_model": "openai/gpt-oss-20b",
        "request_count": 1,
        "usage_reported": True,
        "input_tokens": 120,
        "cached_input_tokens": 20,
        "output_tokens": 35,
        "total_tokens": 155,
    }


def test_live_groq_cost_requires_matching_pricing_and_provider_usage(monkeypatch):
    from scripts.evaluate_groq import estimate_cost

    pricing = {"model": "openai/gpt-oss-20b", "usd_per_million_tokens": {"input": 0.17, "cached_input": 0.09, "output": 0.36}}
    assert estimate_cost({"request_count": 0}, pricing) == 0
    assert estimate_cost({"request_count": 1, "usage_reported": False}, pricing) is None
    cost = estimate_cost({
        "request_count": 1,
        "usage_reported": True,
        "model": "openai/gpt-oss-20b",
        "input_tokens": 1000000,
        "cached_input_tokens": 100000,
        "output_tokens": 500000,
    }, pricing)
    assert cost == 0.342
    with pytest.raises(RuntimeError, match="No verified pricing snapshot"):
        estimate_cost({"request_count": 1, "usage_reported": True, "model": "different-model"}, pricing)


def test_production_usage_cost_is_null_for_unknown_model_and_uses_dated_snapshot():
    from app.llm_usage import estimate_cost

    usage = {
        "request_count": 2,
        "usage_reported": True,
        "model": "openai/gpt-oss-20b",
        "input_tokens": 1000,
        "cached_input_tokens": 100,
        "output_tokens": 250,
    }
    estimate = estimate_cost(usage)
    assert estimate["estimated_cost_usd"] == 0.000252
    assert estimate["pricing_snapshot_date"] == "2026-12-22"
    assert "console.groq.com/docs/model/openai/gpt-oss-20b" in estimate["pricing_source"]
    assert estimate_cost({**usage, "model": "different-model"})["estimated_cost_usd"] is None


def test_chat_returns_token_usage_and_dated_cost_without_exposing_key(client, user_factory, monkeypatch):
    from app import main as main_module

    class FakeProvider:
        model = "openai/gpt-oss-20b"
        def usage_snapshot(self):
            return {
                "provider": "groq",
                "model": self.model,
                "configured_model": self.model,
                "request_count": 1,
                "usage_reported": True,
                "input_tokens": 1000,
                "cached_input_tokens": 100,
                "output_tokens": 250,
                "total_tokens": 1250,
            }

    provider = FakeProvider()
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setattr(main_module.GroqProvider, "from_environment", classmethod(lambda cls: provider))
    monkeypatch.setattr(main_module, "handle_groq_chat", lambda *args, **kwargs: {
        "session_id": "evaluation-session",
        "text": "Reviewed. Reply yes to place the order.",
        "tool_calls": [],
        "cart": {"items": []},
        "order": None,
    })
    headers = user_factory("veg", [], "Bengaluru", 500)
    response = client.post("/api/chat", headers=headers, json={"message": "find lunch", "language": "hi"})
    assert response.status_code == 200
    data = next(line.removeprefix("data: ") for line in response.text.splitlines() if line.startswith("data: ") and "llm_usage" in line)
    result = json.loads(data)
    assert result["llm_provider"] == "groq"
    assert result["llm_usage"]["total_tokens"] == 1250
    assert result["llm_usage"]["estimated_cost_usd"] == 0.000252
    assert result["llm_usage"]["pricing_snapshot_date"] == "2026-12-22"
    assert "gsk_" not in response.text


def test_live_groq_evaluation_refuses_to_run_without_a_server_secret(monkeypatch):
    from scripts.evaluate_groq import run

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="No request was sent"):
        run(1)
