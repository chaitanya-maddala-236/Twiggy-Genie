from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .db import Cart, CartItem, Dish, Order, OrderConfirmation, OrderItem, OrderStatusEvent, Restaurant, User, UserProfile, utc_naive, utcnow
from .security import token_digest


class CommerceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def normalize_allergen(value: str) -> str:
    value = value.strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {"peanuts": "peanut", "tree_nuts": "tree_nut", "nuts": "tree_nut", "milk": "dairy", "prawns": "shellfish", "prawn": "shellfish"}
    return aliases.get(value, value)


def profile_for(db: Session, user_id: str) -> UserProfile:
    profile = db.get(UserProfile, user_id)
    if profile is None:
        raise CommerceError("PROFILE_NOT_FOUND", "Your profile could not be found.", 404)
    return profile


def _coords(profile: UserProfile) -> tuple[float, float]:
    if profile.latitude is not None and profile.longitude is not None:
        return profile.latitude, profile.longitude
    return CITY_CENTERS.get(profile.city, (0.0, 0.0))


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    value = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1, math.sqrt(value)))


def eta_minutes(profile: UserProfile, restaurant: Restaurant, prep_minutes: int = 0) -> int:
    lat, lng = _coords(profile)
    distance = _distance_km(lat, lng, restaurant.latitude, restaurant.longitude)
    travel = 5 + math.ceil(distance * 3)  # 20 km/h plus a five-minute handoff buffer
    return int(prep_minutes) + travel


def dish_eligibility(profile: UserProfile, dish: Dish) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    diet = profile.diet.lower()
    if diet == "veg" and dish.veg_type != "veg":
        reasons.append("diet")
    elif diet == "eggetarian" and dish.veg_type == "nonveg":
        reasons.append("diet")
    elif diet == "jain" and not dish.jain_friendly:
        reasons.append("diet")
    requested = {normalize_allergen(a) for a in (profile.allergens or [])}
    found = {normalize_allergen(a) for a in (dish.allergens or [])}
    if requested.intersection(found):
        reasons.append("allergen")
    if requested and dish.allergens is None:
        reasons.append("allergen_info_unknown")
    return not reasons, reasons


def _restaurant_item(restaurant: Restaurant, profile: UserProfile) -> dict[str, Any]:
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "is_open": restaurant.is_open,
        "eta_minutes": eta_minutes(profile, restaurant),
        "price_band": restaurant.price_band,
    }


def search_restaurants(
    db: Session,
    user_id: str,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    max_total: int | None = None,
    open_now: bool = True,
    limit: int = 20,
) -> dict[str, Any]:
    profile = profile_for(db, user_id)
    query = select(Restaurant)
    effective_city = city or profile.city
    query = query.where(Restaurant.city.ilike(effective_city))
    if cuisine:
        query = query.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        query = query.where(Restaurant.rating >= min_rating)
    if open_now:
        query = query.where(Restaurant.is_open.is_(True))
    rows = db.scalars(query.order_by(Restaurant.rating.desc()).limit(max(100, min(limit * 5, 250)))).all()
    results = []
    for restaurant in rows:
        eta = eta_minutes(profile, restaurant)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        results.append(_restaurant_item(restaurant, profile))
    return {
        "restaurants": results[: max(1, min(limit, 50))],
        "applied_constraints": {
            "city": effective_city,
            "diet": profile.diet,
            "allergens": profile.allergens or [],
            "budget_rupees": max_total if max_total is not None else profile.budget_rupees,
            "max_eta_minutes": max_eta_minutes,
        },
        "next_cursor": None,
    }


def get_menu(
    db: Session,
    user_id: str,
    restaurant_id: str,
    *,
    query_text: str | None = None,
    max_price: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    profile = profile_for(db, user_id)
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError("NOT_FOUND", "That restaurant could not be found.", 404)
    query = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if query_text:
        for word in [w for w in query_text.split() if len(w) > 2]:
            query = query.where(Dish.name.ilike(f"%{word}%"))
    if max_price is not None:
        query = query.where(Dish.price_rupees <= max_price)
    if min_spice_level is not None:
        query = query.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        query = query.where(Dish.spice_level <= max_spice_level)
    dishes = db.scalars(query.order_by(Dish.rating.desc()).limit(max(1, min(limit, 100)))).all()
    return {
        "restaurant": _restaurant_item(restaurant, profile),
        "dishes": [
            {
                "id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "price_rupees": dish.price_rupees,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
                "eta_minutes": eta_minutes(profile, restaurant, dish.prep_minutes),
                "eligible_for_profile": dish_eligibility(profile, dish)[0],
                "rejection_reasons": dish_eligibility(profile, dish)[1],
            }
            for dish in dishes
        ],
    }


def get_active_cart(db: Session, user_id: str) -> Cart:
    cart = db.execute(
        select(Cart).options(joinedload(Cart.items).joinedload(CartItem.dish)).where(Cart.user_id == user_id, Cart.status == "ACTIVE")
    ).unique().scalar_one_or_none()
    if cart is None:
        profile = profile_for(db, user_id)
        cart = Cart(user_id=user_id, budget_limit_rupees=profile.budget_rupees)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def _cart_total(cart: Cart) -> int:
    return sum(item.quantity * item.unit_price_rupees for item in cart.items)


def serialize_cart(db: Session, user_id: str) -> dict[str, Any]:
    profile = profile_for(db, user_id)
    cart = get_active_cart(db, user_id)
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    items = []
    eta = 0
    for item in cart.items:
        dish = item.dish
        eligible, reasons = dish_eligibility(profile, dish)
        if restaurant:
            eta = max(eta, eta_minutes(profile, restaurant, dish.prep_minutes))
        items.append({
            "dish_id": dish.id,
            "name": dish.name,
            "quantity": item.quantity,
            "unit_price_rupees": item.unit_price_rupees,
            "line_total_rupees": item.quantity * item.unit_price_rupees,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "allergens": dish.allergens,
            "eligible": eligible,
            "rejection_reasons": reasons,
        })
    total = _cart_total(cart)
    return {
        "cart_id": cart.id,
        "revision": cart.revision,
        "restaurant": _restaurant_item(restaurant, profile) if restaurant else None,
        "items": items,
        "subtotal_rupees": total,
        "fees_rupees": 0,
        "total_rupees": total,
        "budget_limit_rupees": cart.budget_limit_rupees,
        "eta_minutes": eta,
        "is_valid": bool(items) and all(i["eligible"] for i in items) and total <= cart.budget_limit_rupees,
    }


def add_to_cart(db: Session, user_id: str, dish_id: str, quantity: int, max_total: int | None = None) -> dict[str, Any]:
    if quantity < 1 or quantity > 20:
        raise CommerceError("VALIDATION_ERROR", "Quantity must be between 1 and 20.")
    profile = profile_for(db, user_id)
    dish = db.scalar(select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id))
    if dish is None:
        raise CommerceError("NOT_FOUND", "That dish could not be found.", 404)
    restaurant = dish.restaurant
    if not restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "This restaurant is closed and cannot accept orders.")
    eligible, reasons = dish_eligibility(profile, dish)
    if not eligible:
        code = "RESTRICTION_VIOLATION" if "allergen" in reasons or "diet" in reasons else "ITEM_UNAVAILABLE"
        raise CommerceError(code, "This dish does not meet the dietary or allergen restrictions on your profile.")
    cart = get_active_cart(db, user_id)
    if cart.restaurant_id and cart.restaurant_id != restaurant.id and cart.items:
        raise CommerceError("CART_RESTAURANT_CONFLICT", "Your cart already contains items from another restaurant.")
    if not cart.restaurant_id or not cart.items:
        cart.restaurant_id = restaurant.id
    if max_total is not None:
        if max_total < 1:
            raise CommerceError("VALIDATION_ERROR", "The cart limit must be positive.")
        cart.budget_limit_rupees = max_total
    else:
        cart.budget_limit_rupees = profile.budget_rupees
    existing = next((item for item in cart.items if item.dish_id == dish.id), None)
    if existing:
        existing.quantity += quantity
    else:
        cart.items.append(CartItem(dish_id=dish.id, quantity=quantity, unit_price_rupees=dish.price_rupees))
    new_total = _cart_total(cart)
    if new_total > cart.budget_limit_rupees:
        db.rollback()
        raise CommerceError("BUDGET_EXCEEDED", f"The cart total would be ₹{new_total}, above the active ₹{cart.budget_limit_rupees} limit.")
    cart.revision += 1
    db.commit()
    return serialize_cart(db, user_id)


def remove_from_cart(db: Session, user_id: str, dish_id: str) -> dict[str, Any]:
    cart = get_active_cart(db, user_id)
    item = next((item for item in cart.items if item.dish_id == dish_id), None)
    if item is None:
        raise CommerceError("NOT_FOUND", "That item is not in your cart.", 404)
    cart.items.remove(item)
    if not cart.items:
        cart.restaurant_id = None
    cart.revision += 1
    db.commit()
    return serialize_cart(db, user_id)


def set_cart_quantity(db: Session, user_id: str, dish_id: str, quantity: int) -> dict[str, Any]:
    if quantity < 0 or quantity > 20:
        raise CommerceError("VALIDATION_ERROR", "Quantity must be between 0 and 20.")
    cart = get_active_cart(db, user_id)
    item = next((item for item in cart.items if item.dish_id == dish_id), None)
    if item is None:
        raise CommerceError("NOT_FOUND", "That item is not in your cart.", 404)
    if quantity == 0:
        cart.items.remove(item)
        if not cart.items:
            cart.restaurant_id = None
    else:
        profile = profile_for(db, user_id)
        eligible, _ = dish_eligibility(profile, item.dish)
        if not eligible or not item.dish.restaurant.is_open:
            raise CommerceError("RESTRICTION_VIOLATION", "The item no longer meets your profile restrictions or availability.")
        previous = item.quantity
        item.quantity = quantity
        if _cart_total(cart) > cart.budget_limit_rupees:
            item.quantity = previous
            raise CommerceError("BUDGET_EXCEEDED", "That quantity would exceed the active cart limit.")
    cart.revision += 1
    db.commit()
    return serialize_cart(db, user_id)


def clear_cart(db: Session, user_id: str) -> dict[str, Any]:
    cart = get_active_cart(db, user_id)
    cart.items.clear()
    cart.restaurant_id = None
    cart.revision += 1
    db.commit()
    return serialize_cart(db, user_id)


def _canonical_cart(cart: Cart) -> str:
    rows = sorted((item.dish_id, item.quantity, item.unit_price_rupees) for item in cart.items)
    return json.dumps({"cart": cart.id, "revision": cart.revision, "restaurant": cart.restaurant_id, "items": rows}, separators=(",", ":"))


def _cart_hash(cart: Cart) -> str:
    return hashlib.sha256(_canonical_cart(cart).encode()).hexdigest()


def preview_order(db: Session, user_id: str) -> dict[str, Any]:
    profile = profile_for(db, user_id)
    cart = get_active_cart(db, user_id)
    if not cart.items or not cart.restaurant_id:
        raise CommerceError("CART_EMPTY", "Add a dish before previewing the order.")
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "This restaurant cannot accept the order right now.")
    for item in cart.items:
        eligible, _ = dish_eligibility(profile, item.dish)
        if not eligible:
            raise CommerceError("RESTRICTION_VIOLATION", "The cart contains an item that no longer meets your profile restrictions.")
    total = _cart_total(cart)
    if total > cart.budget_limit_rupees:
        raise CommerceError("BUDGET_EXCEEDED", "The cart is above the active budget limit.")
    raw_id = secrets.token_urlsafe(32)
    ttl = int(os.getenv("ORDER_CONFIRMATION_TTL_SECONDS", "300"))
    expires_at = utcnow() + timedelta(seconds=ttl)
    confirmation = OrderConfirmation(
        id_hash=token_digest(raw_id),
        user_id=user_id,
        cart_id=cart.id,
        cart_revision=cart.revision,
        cart_hash=_cart_hash(cart),
        total_rupees=total,
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()
    snapshot = serialize_cart(db, user_id)
    return {
        "confirmation_id": raw_id,
        "expires_at": expires_at.isoformat() + "Z",
        "cart_revision": cart.revision,
        "restaurant": snapshot["restaurant"],
        "items": snapshot["items"],
        "delivery_address": profile.address or f"{profile.city} address not set",
        "subtotal_rupees": total,
        "fees_rupees": 0,
        "total_rupees": total,
        "eta_minutes": snapshot["eta_minutes"],
        "requires_high_value_confirmation": total > 2000,
    }


def _order_view(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.public_id,
        "status": order.status,
        "restaurant": {"id": order.restaurant.id, "name": order.restaurant.name},
        "total_rupees": order.total_rupees,
        "eta_minutes": order.eta_minutes,
        "delivery_address": order.delivery_address,
        "items": [{"dish_id": item.dish_id, "name": item.dish_name, "quantity": item.quantity, "unit_price_rupees": item.unit_price_rupees} for item in order.items],
        "timeline": [{"status": event.status, "created_at": utc_naive(event.created_at).isoformat() + "Z"} for event in sorted(order.events, key=lambda event: utc_naive(event.created_at))],
    }


def place_order(db: Session, user_id: str, confirmation_id: str) -> dict[str, Any]:
    confirmation = db.scalar(
        select(OrderConfirmation).where(OrderConfirmation.id_hash == token_digest(confirmation_id)).with_for_update()
    )
    if confirmation is None or confirmation.user_id != user_id:
        raise CommerceError("CONFIRMATION_INVALID", "That order confirmation is invalid.")
    if confirmation.used_at is not None:
        raise CommerceError("CONFIRMATION_USED", "That confirmation has already been used.")
    if utc_naive(confirmation.expires_at) <= utcnow():
        raise CommerceError("CONFIRMATION_EXPIRED", "That confirmation expired. Preview your cart again.")
    cart = db.scalar(select(Cart).options(joinedload(Cart.items).joinedload(CartItem.dish)).where(Cart.id == confirmation.cart_id, Cart.user_id == user_id))
    if cart is None or cart.status != "ACTIVE" or cart.revision != confirmation.cart_revision or _cart_hash(cart) != confirmation.cart_hash:
        raise CommerceError("CONFIRMATION_STALE", "Your cart changed after preview. Preview it again.")
    profile = profile_for(db, user_id)
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "This restaurant is closed and cannot accept orders.")
    for item in cart.items:
        eligible, _ = dish_eligibility(profile, item.dish)
        if not eligible:
            raise CommerceError("RESTRICTION_VIOLATION", "The cart no longer meets your profile restrictions.")
    total = _cart_total(cart)
    if total != confirmation.total_rupees or total > cart.budget_limit_rupees:
        raise CommerceError("CONFIRMATION_STALE", "The order total changed after preview. Preview it again.")
    eta = max(eta_minutes(profile, restaurant, item.dish.prep_minutes) for item in cart.items)
    order = Order(
        public_id=f"TG-{secrets.token_hex(4).upper()}",
        user_id=user_id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total_rupees=total,
        eta_minutes=eta,
        delivery_address=profile.address or f"{profile.city} address not set",
    )
    for item in cart.items:
        order.items.append(OrderItem(dish_id=item.dish_id, dish_name=item.dish.name, quantity=item.quantity, unit_price_rupees=item.unit_price_rupees))
    order.events.append(OrderStatusEvent(status="PLACED"))
    confirmation.used_at = utcnow()
    cart.status = "ORDERED"
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order_view(order)


def get_order(db: Session, user_id: str, order_id: str) -> dict[str, Any]:
    order = db.scalar(select(Order).options(joinedload(Order.items), joinedload(Order.events), joinedload(Order.restaurant)).where(Order.public_id == order_id, Order.user_id == user_id))
    if order is None:
        raise CommerceError("NOT_FOUND", "That order could not be found.", 404)
    return _order_view(order)


def cancel_order(db: Session, user_id: str, order_id: str) -> dict[str, Any]:
    order = db.scalar(select(Order).options(joinedload(Order.items), joinedload(Order.events), joinedload(Order.restaurant)).where(Order.public_id == order_id, Order.user_id == user_id))
    if order is None:
        raise CommerceError("NOT_FOUND", "That order could not be found.", 404)
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise CommerceError("ORDER_NOT_CANCELLABLE", "This order can no longer be cancelled.")
    order.status = "CANCELLED"
    order.events.append(OrderStatusEvent(status="CANCELLED"))
    db.commit()
    return _order_view(order)


def advance_order_lifecycle(db: Session, step_seconds: int = 8) -> int:
    transitions = {"PLACED": "ACCEPTED", "ACCEPTED": "PREPARING", "PREPARING": "OUT_FOR_DELIVERY", "OUT_FOR_DELIVERY": "DELIVERED"}
    now = utcnow()
    changed = 0
    orders = db.scalars(select(Order).where(Order.status.in_(list(transitions.keys())))).all()
    for order in orders:
        elapsed = (now - utc_naive(order.created_at)).total_seconds()
        expected_steps = min(4, int(elapsed // max(1, step_seconds)))
        target_index = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"].index(order.status)
        if expected_steps > target_index:
            next_status = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"][target_index + 1]
            order.status = next_status
            order.events.append(OrderStatusEvent(status=next_status))
            changed += 1
    if changed:
        db.commit()
    return changed


def profile_view(user: User) -> dict[str, Any]:
    profile = user.profile
    return {
        "id": user.id,
        "display_name": user.display_name,
        "email": user.email,
        "city": profile.city,
        "diet": profile.diet,
        "allergens": profile.allergens or [],
        "budget": profile.budget_rupees,
        "address": profile.address,
        "latitude": profile.latitude,
        "longitude": profile.longitude,
    }
