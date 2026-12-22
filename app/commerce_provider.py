from __future__ import annotations

import os
from typing import Any, Protocol

from sqlalchemy.orm import Session

from . import commerce
from .db import Dish, Restaurant, UserProfile


class RestaurantProvider(Protocol):
    """Restaurant catalogue and availability operations used by Genie and MCP."""

    provider_id: str

    def search_restaurants(self, db: Session, user_id: str, **filters: Any) -> dict[str, Any]: ...
    def get_restaurant_menu(self, db: Session, user_id: str, restaurant_id: str, **filters: Any) -> dict[str, Any]: ...
    def check_availability(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]: ...
    def get_delivery_estimate(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]: ...


class OrderProvider(Protocol):
    """Order lifecycle operations used by the commerce API and MCP tools."""

    provider_id: str

    def create_order(self, db: Session, user_id: str, confirmation_id: str) -> dict[str, Any]: ...
    def get_order_status(self, db: Session, user_id: str, order_id: str, *, advance: bool = True) -> dict[str, Any]: ...
    def cancel_order(self, db: Session, user_id: str, order_id: str) -> dict[str, Any]: ...


class TwiggyLocalProvider:
    """Working seeded-catalog commerce provider with simulated order fulfillment."""

    provider_id = "twiggy_local"
    fulfillment_mode = "SIMULATED"

    def search_restaurants(self, db: Session, user_id: str, **filters: Any) -> dict[str, Any]:
        result = commerce.search_restaurants(db, user_id, **filters)
        result["provider_id"] = self.provider_id
        result["catalog_mode"] = "SEEDED_LOCAL_DATASET"
        return result

    def get_restaurant_menu(self, db: Session, user_id: str, restaurant_id: str, **filters: Any) -> dict[str, Any]:
        result = commerce.get_menu(db, user_id, restaurant_id, **filters)
        result["provider_id"] = self.provider_id
        result["catalog_mode"] = "SEEDED_LOCAL_DATASET"
        return result

    def check_availability(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]:
        restaurant = db.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise commerce.CommerceError("NOT_FOUND", "That restaurant could not be found.", 404)
        dish = db.get(Dish, dish_id) if dish_id else None
        if dish_id and (dish is None or dish.restaurant_id != restaurant.id):
            raise commerce.CommerceError("ITEM_UNAVAILABLE", "That dish is not on this restaurant's menu.")
        profile = commerce.profile_for(db, user_id)
        eligible, reasons = (commerce.dish_eligibility(profile, dish) if dish else (True, []))
        available = bool(commerce.restaurant_is_open(restaurant) and (dish is None or eligible))
        return {
            "provider_id": self.provider_id,
            "restaurant_id": restaurant.id,
            "restaurant_open": commerce.restaurant_is_open(restaurant),
            "availability_source": "SEEDED_DATASET_AND_OPEN_HOURS",
            "dish_id": dish.id if dish else None,
            "dish_available": available,
            "restriction_reasons": reasons,
        }

    def get_delivery_estimate(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]:
        restaurant = db.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise commerce.CommerceError("NOT_FOUND", "That restaurant could not be found.", 404)
        dish = db.get(Dish, dish_id) if dish_id else None
        if dish_id and (dish is None or dish.restaurant_id != restaurant.id):
            raise commerce.CommerceError("ITEM_UNAVAILABLE", "That dish is not on this restaurant's menu.")
        profile: UserProfile = commerce.profile_for(db, user_id)
        return {
            "provider_id": self.provider_id,
            "restaurant_id": restaurant.id,
            "dish_id": dish.id if dish else None,
            "eta_minutes": commerce.eta_minutes(profile, restaurant, dish.prep_minutes if dish else 0),
            "estimate_mode": "DISTANCE_BASED_SIMULATION",
        }

    def add_to_cart(self, db: Session, user_id: str, dish_id: str, quantity: int, *, max_total: int | None = None, operation: str = "add") -> dict[str, Any]:
        return commerce.add_to_cart(db, user_id, dish_id, quantity, max_total=max_total, operation=operation)

    def remove_from_cart(self, db: Session, user_id: str, dish_id: str) -> dict[str, Any]:
        return commerce.remove_from_cart(db, user_id, dish_id)

    def set_cart_quantity(self, db: Session, user_id: str, dish_id: str, quantity: int) -> dict[str, Any]:
        return commerce.set_cart_quantity(db, user_id, dish_id, quantity)

    def clear_cart(self, db: Session, user_id: str) -> dict[str, Any]:
        return commerce.clear_cart(db, user_id)

    def view_cart(self, db: Session, user_id: str) -> dict[str, Any]:
        return commerce.serialize_cart(db, user_id)

    def preview_order(self, db: Session, user_id: str, *, high_value_approved: bool = False) -> dict[str, Any]:
        return commerce.preview_order(db, user_id, high_value_approved=high_value_approved)

    def create_order(self, db: Session, user_id: str, confirmation_id: str) -> dict[str, Any]:
        result = commerce.place_order(db, user_id, confirmation_id)
        return self._mark_simulated(result)

    def get_order_status(self, db: Session, user_id: str, order_id: str, *, advance: bool = True) -> dict[str, Any]:
        if advance:
            commerce.advance_order_lifecycle(db, step_seconds=int(os.getenv("ORDER_STEP_SECONDS", "8")))
        return self._mark_simulated(commerce.get_order(db, user_id, order_id))

    def cancel_order(self, db: Session, user_id: str, order_id: str) -> dict[str, Any]:
        return self._mark_simulated(commerce.cancel_order(db, user_id, order_id))

    @classmethod
    def _mark_simulated(cls, order: dict[str, Any]) -> dict[str, Any]:
        return {**order, "provider_id": cls.provider_id, "fulfillment_mode": cls.fulfillment_mode, "payment_mode": "NOT_CHARGED"}


class _UnconfiguredPartnerProvider:
    """Explicit extension point that fails closed until authorized APIs exist."""

    provider_id = "partner_unconfigured"
    partner_name = "Food-delivery partner"

    def _unavailable(self) -> None:
        raise commerce.CommerceError(
            "PARTNER_PROVIDER_NOT_CONFIGURED",
            f"{self.partner_name} integration needs authorized partner API access. Twiggy's seeded local provider remains available.",
            503,
        )

    def search_restaurants(self, db: Session, user_id: str, **filters: Any) -> dict[str, Any]:
        self._unavailable()

    def get_restaurant_menu(self, db: Session, user_id: str, restaurant_id: str, **filters: Any) -> dict[str, Any]:
        self._unavailable()

    def check_availability(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]:
        self._unavailable()

    def get_delivery_estimate(self, db: Session, user_id: str, restaurant_id: str, dish_id: str | None = None) -> dict[str, Any]:
        self._unavailable()

    def add_to_cart(self, db: Session, user_id: str, dish_id: str, quantity: int, *, max_total: int | None = None, operation: str = "add") -> dict[str, Any]:
        self._unavailable()

    def remove_from_cart(self, db: Session, user_id: str, dish_id: str) -> dict[str, Any]:
        self._unavailable()

    def set_cart_quantity(self, db: Session, user_id: str, dish_id: str, quantity: int) -> dict[str, Any]:
        self._unavailable()

    def clear_cart(self, db: Session, user_id: str) -> dict[str, Any]:
        self._unavailable()

    def view_cart(self, db: Session, user_id: str) -> dict[str, Any]:
        self._unavailable()

    def preview_order(self, db: Session, user_id: str, *, high_value_approved: bool = False) -> dict[str, Any]:
        self._unavailable()

    def create_order(self, db: Session, user_id: str, confirmation_id: str) -> dict[str, Any]:
        self._unavailable()

    def get_order_status(self, db: Session, user_id: str, order_id: str, *, advance: bool = True) -> dict[str, Any]:
        self._unavailable()

    def cancel_order(self, db: Session, user_id: str, order_id: str) -> dict[str, Any]:
        self._unavailable()


class SwiggyProvider(_UnconfiguredPartnerProvider):
    provider_id = "swiggy"
    partner_name = "Swiggy"


class ZomatoProvider(_UnconfiguredPartnerProvider):
    provider_id = "zomato"
    partner_name = "Zomato"


def get_commerce_provider() -> TwiggyLocalProvider | SwiggyProvider | ZomatoProvider:
    name = os.getenv("COMMERCE_PROVIDER", "twiggy_local").strip().lower()
    if name in {"twiggy_local", "local", "twiggy"}:
        return TwiggyLocalProvider()
    if name == "swiggy":
        return SwiggyProvider()
    if name == "zomato":
        return ZomatoProvider()
    raise commerce.CommerceError("COMMERCE_PROVIDER_INVALID", "COMMERCE_PROVIDER must be twiggy_local, swiggy, or zomato.", 500)
