from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app import commerce
from app.commerce_provider import SwiggyProvider, TwiggyLocalProvider, ZomatoProvider
from app.db import Dish, Restaurant, SessionLocal
from app.llm_provider import GroqProvider, LLMConfigurationError, LLMProviderError, validate_llm_configuration
from app.security import resolve_token
import app.main as main_module
import app.groq_agent as groq_agent


def test_local_commerce_provider_reports_dataset_availability_and_eta(client, user_factory, monkeypatch):
    monkeypatch.setenv("COMMERCE_PROVIDER", "twiggy_local")
    headers = user_factory("veg", [], "Bengaluru", 1000)
    restaurants = client.get("/api/restaurants", headers=headers).json()
    assert restaurants["provider_id"] == "twiggy_local"
    assert restaurants["catalog_mode"] == "SEEDED_LOCAL_DATASET"
    restaurant_id = restaurants["restaurants"][0]["id"]
    menu = client.get(f"/api/restaurants/{restaurant_id}/menu", headers=headers).json()
    assert menu["provider_id"] == "twiggy_local"
    dish = next(row for row in menu["dishes"] if row["eligible_for_profile"])

    with SessionLocal() as db:
        user = resolve_token(db, headers["Authorization"].split(" ", 1)[1])
        assert user
        restaurant = db.get(Restaurant, restaurant_id)
        assert restaurant is not None
        user.profile.latitude = restaurant.latitude
        user.profile.longitude = restaurant.longitude
        db.commit()
        provider = TwiggyLocalProvider()
        availability = provider.check_availability(db, user.id, restaurant_id, dish["id"])
        estimate = provider.get_delivery_estimate(db, user.id, restaurant_id, dish["id"])
        assert availability["restaurant_open"] is True
        assert availability["dish_available"] is True
        assert estimate["estimate_mode"] == "DISTANCE_BASED_SIMULATION"
        assert estimate["eta_minutes"] == dish["prep_minutes"] + 5


def test_local_order_is_explicitly_marked_simulated_and_tracks(client, user_factory, monkeypatch):
    monkeypatch.setenv("COMMERCE_PROVIDER", "twiggy_local")
    headers = user_factory("veg", [], "Bengaluru", 3000)
    restaurants = client.get("/api/restaurants", headers=headers).json()["restaurants"]
    restaurant_id = restaurants[0]["id"]
    menu = client.get(f"/api/restaurants/{restaurant_id}/menu", headers=headers).json()["dishes"]
    dish = next(row for row in menu if row["eligible_for_profile"] and row["price_rupees"] < 500)
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": dish["id"], "quantity": 1}).status_code == 200
    preview = client.post("/api/orders/preview", headers=headers).json()
    order_response = client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]})
    assert order_response.status_code == 200
    order = order_response.json()
    assert order["provider_id"] == "twiggy_local"
    assert order["fulfillment_mode"] == "SIMULATED"

    tracked = client.get(f"/api/orders/{order['order_id']}", headers=headers)
    assert tracked.status_code == 200
    assert tracked.json()["provider_id"] == "twiggy_local"
    assert tracked.json()["fulfillment_mode"] == "SIMULATED"


@pytest.mark.parametrize("provider_type", [SwiggyProvider, ZomatoProvider])
def test_partner_providers_fail_closed_without_authorized_api(provider_type):
    provider = provider_type()
    with pytest.raises(commerce.CommerceError) as error:
        provider.search_restaurants(None, "user", city="Bengaluru")
    assert error.value.code == "PARTNER_PROVIDER_NOT_CONFIGURED"
    assert "authorized partner API access" in error.value.message


def test_partner_selection_returns_clear_api_error_without_fabricated_catalog(client, user_factory, monkeypatch):
    monkeypatch.setenv("COMMERCE_PROVIDER", "swiggy")
    headers = user_factory("veg", [], "Bengaluru", 500)
    response = client.get("/api/restaurants", headers=headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PARTNER_PROVIDER_NOT_CONFIGURED"
    monkeypatch.setenv("COMMERCE_PROVIDER", "twiggy_local")
    assert client.get("/api/restaurants", headers=headers).status_code == 200


def test_missing_groq_configuration_is_visible_but_local_commerce_keeps_working(client, user_factory, monkeypatch, caplog):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    validate_llm_configuration()
    assert "GROQ_API_KEY is missing" in caplog.text
    headers = user_factory("veg", [], "Bengaluru", 500)
    response = client.post("/api/chat", headers=headers, json={"message": "find lunch"})
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["error"]["message"]
    assert client.get("/api/restaurants", headers=headers).status_code == 200


def test_configured_provider_failure_does_not_fall_back_or_claim_order(client, user_factory, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "server-test-secret")
    headers = user_factory("veg", [], "Bengaluru", 500)

    def failed_provider(*args, **kwargs):
        raise LLMProviderError("LLM_TIMEOUT", "Groq timed out safely.", 504)

    monkeypatch.setattr(main_module, "handle_groq_chat", failed_provider)
    response = client.post("/api/chat", headers=headers, json={"message": "place my order"})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "LLM_TIMEOUT"
    assert client.get("/api/orders", headers=headers).json()["orders"] == []


def test_groq_meal_request_cannot_be_filtered_as_a_cuisine(client, user_factory, monkeypatch):
    headers = user_factory("veg", [], "Bengaluru", 500)
    with SessionLocal() as db:
        user = resolve_token(db, headers["Authorization"].split(" ", 1)[1])
        assert user
        captured = []

        def record_invoke(user_id, tool, *args, **kwargs):
            if tool is groq_agent.search_restaurants:
                captured.append(kwargs)
                return {"restaurants": [], "applied_constraints": {}}
            if tool is groq_agent.view_cart:
                return {"items": [], "total_rupees": 0}
            raise AssertionError(f"Unexpected tool call {tool}")

        class FakeProvider:
            def __init__(self):
                self.responses = [
                    {
                        "role": "assistant",
                        "tool_calls": [{"id": "search-1", "type": "function", "function": {"name": "search_restaurants", "arguments": json.dumps({"city": "Bengaluru", "cuisine": "breakfast", "open_now": True, "limit": 20})}}],
                    },
                    {"role": "assistant", "content": "I checked the available restaurants."},
                ]

            def call_tools(self, messages, tools):
                return self.responses.pop(0)

            def handle_tool_results(self, messages, assistant_message, tool_results):
                messages.append(assistant_message)
                messages.extend({"role": "tool", **item} for item in tool_results)

        monkeypatch.setattr(groq_agent, "_invoke", record_invoke)
        result = groq_agent.handle_groq_chat(db, user.id, "Find vegetarian breakfast options under 300", provider=FakeProvider())
        assert result["text"] == "I checked the available restaurants."
        assert captured and captured[0]["cuisine"] is None


def test_groq_provider_handles_structured_tool_calls_and_streaming(monkeypatch):
    provider = GroqProvider("server-test-secret", model="openai/gpt-oss-20b")
    tool_message = {"role": "assistant", "content": None, "tool_calls": [{"id": "tc-1", "type": "function", "function": {"name": "view_cart", "arguments": "{}"}}]}

    class Response:
        status_code = 200

        def json(self):
            return {"choices": [{"message": tool_message}]}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: Response())
    result = provider.call_tools([{"role": "user", "content": "show cart"}], [{"type": "function"}])
    assert result["tool_calls"][0]["function"]["name"] == "view_cart"

    class StreamResponse:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"hello"}}]}'
            yield "data: [DONE]"

    monkeypatch.setattr(httpx, "stream", lambda *args, **kwargs: StreamResponse())
    assert "".join(provider.stream_response([{"role": "user", "content": "hello"}])) == "hello"


def test_groq_provider_validates_key_and_maps_timeout_without_secret_leak(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(LLMConfigurationError) as error:
        GroqProvider.from_environment()
    assert error.value.code == "LLM_NOT_CONFIGURED"

    provider = GroqProvider("never-log-this", model="openai/gpt-oss-20b")
    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")))
    with pytest.raises(LLMProviderError) as timeout:
        provider.generate_response([{"role": "user", "content": "hello"}])
    assert timeout.value.code == "LLM_TIMEOUT"
    assert "never-log-this" not in str(timeout.value)


def test_provider_keys_are_not_in_browser_bundle_or_example():
    root = Path(__file__).resolve().parents[1]
    browser_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (root / "web").rglob("*.*")
        if path.suffix.lower() in {".js", ".html", ".css", ".svg"}
    )
    example = (root / ".env.example").read_text(encoding="utf-8")
    assert "GROQ_API_KEY" not in browser_text
    assert "your_groq_api_key" in example
