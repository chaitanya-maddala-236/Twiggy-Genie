from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from mcp.server.fastmcp.exceptions import ToolError

from . import commerce
from .db import Conversation, Dish, Order, OrderItem, Restaurant, UserProfile
from .mcp_server import (
    add_to_cart as mcp_add_to_cart,
    get_menu as mcp_get_menu,
    mcp_user_id,
    place_order as mcp_place_order,
    preview_order as mcp_preview_order,
    search_restaurants as mcp_search_restaurants,
    track_order as mcp_track_order,
    view_cart as mcp_view_cart,
)


def normalize_confirmation(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold(), flags=re.UNICODE).split())


YES_WORDS = {normalize_confirmation(value) for value in (
    "yes", "y", "confirm", "confirm order", "place it", "go ahead", "do it",
    "yes place the order", "yes place order", "go ahead and order", "confirm and place the order",
    "haan", "ha",
)}
NO_WORDS = {normalize_confirmation(value) for value in (
    "no", "n", "cancel", "stop", "not now", "no don't place it", "don't place it",
)}
AMBIGUOUS_CONFIRMATION_WORDS = {normalize_confirmation(value) for value in (
    "looks good", "that looks good", "sounds good", "that sounds good", "okay", "ok", "great", "perfect",
)}
STOPWORDS = {
    "order", "something", "food", "please", "want", "get", "me", "for", "two", "under", "below", "less", "than", "arrives", "arrive", "in", "minutes", "minute", "within", "maximum", "max", "budget", "no", "without", "allergic", "allergy", "i", "am", "is", "a", "an", "the", "that", "my", "and", "or", "to", "of", "with", "from", "at", "on", "near", "nearby", "open", "now", "today", "vegetarian", "veg", "nonveg", "non", "jain", "lunch", "dinner", "breakfast", "brunch", "morning", "evening", "supper", "nashta", "nasta", "midday", "meal", "light", "spicy", "mild", "nice", "healthy", "cheap", "affordable", "quick", "fast", "tasty", "popular", "best", "top", "rated", "rating", "whatever", "they", "recommend", "suggest", "find", "show", "search", "looking", "like", "friendly", "restaurant", "restaurants", "make", "it", "indian", "south", "north", "chinese", "italian", "continental", "mughlai", "andhra", "punjabi", "street", "seafood", "dessert", "desserts", "sweet", "sweets", "tree", "nut", "nuts", "gluten", "free", "dairy", "peanuts", "peanut", "egg", "soy", "office", "people", "person", "family", "kid", "kids", "child", "children", "team", "friends", "city", "bangalore", "bengaluru", "mumbai", "bombay", "delhi", "hyderabad", "chennai", "madras", "pune",
}

SUPPORTED_CITIES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "hyderabad": "Hyderabad", "chennai": "Chennai", "madras": "Chennai", "pune": "Pune",
}

MEAL_DISH_HINTS = {
    "breakfast": re.compile(r"\b(?:dosa|idli|upma|vada|paratha|poha|uttapam|pongal|puri|chole\s+bhature|sprouts\s+chaat|lemon\s+rice|bhel\s+puri|pav\s+bhaji|dabeli|vada\s+pav|tea|coffee|lassi)\b", re.I),
    "lunch": re.compile(r"\b(?:thali|rice|dal|khichdi|biryani|curry|paneer|butter\s+chicken|bowl|salad|paratha|roll|noodles|fish\s+fry|prawn\s+curry|pav\s+bhaji|manchurian)\b", re.I),
    "dinner": re.compile(r"\b(?:biryani|curry|paneer|chicken|mutton|fish|prawn|rice|dal|noodles|thali|roll|khichdi|manchurian|butter\s+chicken)\b", re.I),
}


def _meal_intent(text: str) -> str | None:
    if re.search(r"\b(?:break\s*fast|brunch|morning|subah|nashta|nasta|bfast)\b", text, re.I):
        return "breakfast"
    if re.search(r"\b(?:lunch|midday|dupehar|dopahar)\b", text, re.I):
        return "lunch"
    if re.search(r"\b(?:dinner|supper|evening|raat)\b", text, re.I):
        return "dinner"
    return None


def _dish_matches_meal(dish_name: str, meal: str | None) -> bool:
    return bool(meal and MEAL_DISH_HINTS[meal].search(dish_name))


def _parse_quantity(text: str, default: int = 1) -> int:
    match = re.search(r"\b(?:order|make it|make that|quantity)\s+(\d{1,2})\b", text)
    if match:
        return max(1, min(20, int(match.group(1))))
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    match = re.search(r"\b(?:make it|make that)\s+(one|two|three|four|five|six|seven|eight|nine|ten)\b", text)
    if match:
        return words[match.group(1)]
    for pattern in (
        r"\bfor\s+(one|two|three|four|five|six|seven|eight|nine|ten)\b",
        r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:orders?|items?|portions?|servings?|biryanis?|plates?|thalis?|people)\b",
        r"\b(\d{1,2})\s+(?:orders?|items?|portions?|servings?|biryanis?|plates?|thalis?|people)\b",
    ):
        match = re.search(pattern, text)
        if match:
            value = match.group(1)
            return max(1, min(20, int(value))) if value.isdigit() else words[value]
    return default


def _parse_budget(text: str, default: int) -> tuple[int, bool]:
    match = re.search(r"(?:under|below|less than|maximum|max|within)\s*(?:₹|rs\.?\s*)?([\d,]+)", text, re.I)
    if not match:
        return default, False
    return int(match.group(1).replace(",", "")), True


def _parse_eta(text: str) -> int | None:
    match = re.search(r"(?:arrive\w*\s+in|within|under)\s*(\d+)\s*(?:minutes?|mins?)", text, re.I)
    return int(match.group(1)) if match else None


def _requested_allergen_constraints(text: str) -> tuple[set[str], set[str]]:
    terms = {
        "peanut": r"\b(?:peanuts?|groundnuts?)\b",
        "tree_nut": r"\b(?:tree\s*nuts?|nuts?|almonds?|cashews?|walnuts?)\b",
        "dairy": r"\b(?:dairy|milk|butter|cream|cheese)\b",
        "shellfish": r"\b(?:shellfish|prawns?|shrimp|crabs?|lobster|mollusks?)\b",
        "egg": r"\beggs?\b",
        "soy": r"\b(?:soy|soya)\b",
        "gluten": r"\b(?:gluten|wheat|barley|rye)\b",
        "sesame": r"\bsesame\b",
        "fish": r"\bfish\b",
    }
    exclusions: set[str] = set()
    strict: set[str] = set()
    clauses = re.split(r"\bbut\b|[.;!?]", text, flags=re.I)
    safety_restriction = re.compile(r"\b(?:allerg(?:y|ic)(?:\s+to)?|no|without|avoid(?:ing)?|exclude|excluding|free\s+of|cannot\s+eat|can't\s+have)\b", re.I)
    preference = re.compile(r"\b(?:don't\s+like|do\s+not\s+like|dislike|not\s+keen\s+on|prefer\s+no)\b", re.I)
    for clause in clauses:
        is_strict = bool(safety_restriction.search(clause))
        if not is_strict and not preference.search(clause):
            continue
        for allergen, pattern in terms.items():
            if re.search(pattern, clause, re.I):
                exclusions.add(allergen)
                if is_strict:
                    strict.add(allergen)
    return exclusions, strict


def _requested_allergens(text: str) -> set[str]:
    return _requested_allergen_constraints(text)[0]


def _requested_allergy_risks(text: str) -> set[str]:
    return _requested_allergen_constraints(text)[1]


def _effective_diet(text: str, profile_diet: str) -> str:
    if re.search(r"\b(jain|jain-friendly)\b", text, re.I):
        return "jain"
    if not re.search(r"\bnon[\s-]?veg\b", text, re.I) and re.search(r"\b(?:vegetarian|veg|veggie)\b", text, re.I):
        return "veg"
    return profile_diet


def _cuisine_hint(text: str) -> str | None:
    known = ["Chinese", "South Indian", "North Indian", "Italian", "Continental", "Biryani", "Street Food", "Desserts", "Dessert", "Healthy", "Seafood", "Fast Food", "Mughlai", "Andhra", "Punjabi"]
    lower = text.lower()
    for cuisine in known:
        if cuisine.lower() in lower:
            return cuisine
    return None


def _specific_tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-z]+", text.lower()))
    return {word for word in words if len(word) > 2 and word not in STOPWORDS}


def normalize_hinglish(text: str) -> str:
    normalized = text.lower()
    replacements = [
        (r"सुबह\s+का\s+नाश्ता", "breakfast"),
        (r"रात\s+का\s+खाना", "dinner"),
        (r"नाश्ता", "breakfast"),
        (r"दोपहर", "lunch"),
        (r"([₹]?\s*[\d,]+)\s+के\s+अंदर\b", r"under \1"),
        (r"([₹]?\s*[\d,]+)\s+ke\s+andar\b", r"under \1"),
        (r"मूंगफली\s+नहीं", "no peanut"),
        (r"दूध\s+नहीं", "no dairy"),
        (r"के\s+अंदर", "under"),
        (r"मुझे", " "),
        (r"चाहिए", " "),
        (r"बिना", "without"),
        (r"मूंगफली", "peanut"),
        (r"शाकाहारी", "vegetarian"),
        (r"जैन", "jain"),
        (r"तीखा", "spicy"),
        (r"खाना", "food"),
        (r"दूध", "dairy"),
        (r"एलर्जी", "allergy"),
        (r"जल्दी", "under 30 minutes"),
        (r"हाँ", "yes"),
        (r"नहीं", "no"),
        (r"एक", "one"),
        (r"दो", "two"),
        (r"तीन", "three"),
        (r"चार", "four"),
        (r"प्लेट", "plate"),
        (r"\bbhookh\b|\bbhookha\b", "hungry"),
        (r"\bkuch\b", "something"),
        (r"\bacha\b|\bacchha\b", "nice"),
        (r"\bdo\s+logon\s+ke\s+liye\b", "for two"),
        (r"\bmoongfali\s+nahi\b", "no peanut"),
        (r"\bdoodh\s+nahi\b", "no dairy"),
        (r"\bsoy\s+nahi\b", "no soy"),
        (r"\bke\s+andar\b", "under"),
        (r"\bbina\b", "without"),
        (r"\bteekha\b", "spicy"),
        (r"\bshakahari\b", "vegetarian"),
        (r"\bmoongfali\b", "peanut"),
        (r"\bdoodh\b", "dairy"),
        (r"\bkhaana\b|\bkhana\b", "food"),
        (r"\bmujhe\b|\bchahiye\b|\bplease\b", " "),
        (r"\bnahi\b", "no"),
        (r"\bjaldi\b", "under 30 minutes"),
        (r"\bhaan\b", "yes"),
        (r"\btheek hai\b", "yes"),
        (r"\bsubah\s+ka\s+nashta\b", "breakfast"),
        (r"\bdopahar\b|\bdupehar\b", "lunch"),
        (r"\braat\s+ka\s+khaana\b|\braat\s+ka\s+khana\b", "dinner"),
    ]
    for pattern, replacement in replacements:
        normalized = re.sub(pattern, replacement, normalized, flags=re.I)
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_food_terms(text: str) -> str:
    """Map common regional spellings to searchable catalog vocabulary."""
    aliases = [
        (r"\bidly\b", "idli"),
        (r"\bvadai\b|\bwada\b", "vada"),
        (r"\buthappam\b|\butthappam\b|\buttappa\b", "uttapam"),
        (r"\buppittu\b|\bupittu\b", "upma"),
    ]
    normalized = text
    for pattern, replacement in aliases:
        normalized = re.sub(pattern, replacement, normalized, flags=re.I)
    return normalized


def localize_hinglish(text: str) -> str:
    replacements = [
        ("I found ", "Mujhe mila "),
        (" at ", " par "),
        (" It is ", " Ye hai "),
        ("spice level", "teekha level"),
        ("each, with an estimated delivery time of", "har ek, aur delivery ka estimate"),
        ("minutes. Review the cart preview at", "minute hai. Cart preview dekhein, total"),
        ("and reply yes to place the order.", "aur order place karne ke liye 'haan' bhejein."),
        ("This request would be a high-value order.", "Ye high-value order hoga."),
        ("Confirm that I should prepare the full preview.", "Full preview banane ke liye confirm karein."),
        ("I couldn't find", "Mujhe nahi mila"),
        ("Would you like", "Kya aap chahenge"),
        ("I won't add an unverified dish.", "Main unverified dish cart mein add nahi karunga."),
        ("Understood.", "Theek hai."),
        ("I changed the cart to two", "Maine cart mein do"),
    ]
    result = text
    for source, target in replacements:
        result = result.replace(source, target)
    return result


def _conversation(db: Session, user_id: str, session_id: str | None) -> Conversation:
    conversation = None
    if session_id:
        conversation = db.scalar(select(Conversation).where(Conversation.id == session_id, Conversation.user_id == user_id))
    if conversation is None:
        conversation = Conversation(user_id=user_id, state={})
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
    return conversation


def _call(log: list[dict[str, Any]], name: str, detail: str) -> None:
    log.append({"tool": name, "status": "complete", "detail": detail})


def _invoke_tool(user_id: str, tool, *args, **kwargs):
    context_token = mcp_user_id.set(user_id)
    try:
        from .mcp_client import call_tool, mcp_bearer_token
        bearer = mcp_bearer_token.get()
        if bearer:
            import inspect
            bound = inspect.signature(tool).bind_partial(*args, **kwargs)
            return call_tool(tool.__name__, dict(bound.arguments))
        return tool(*args, **kwargs)
    except ToolError as error:
        code, separator, message = str(error).partition(": ")
        if separator:
            raise commerce.CommerceError(code, message) from error
        raise commerce.CommerceError("TOOL_ERROR", str(error), 500) from error
    finally:
        mcp_user_id.reset(context_token)


def _set_single_cart_quantity(db: Session, user_id: str, quantity: int) -> tuple[str, dict[str, Any], str | None]:
    cart = _invoke_tool(user_id, mcp_view_cart)
    items = cart.get("items", [])
    if not items:
        return "empty", cart, None
    if len(items) != 1:
        return "multiple", cart, None
    dish_id = items[0]["dish_id"]
    updated = _invoke_tool(user_id, mcp_add_to_cart, dish_id, quantity, operation="set")
    return "updated", updated, dish_id


def _clear_cart_with_mcp(user_id: str) -> dict[str, Any]:
    cart = _invoke_tool(user_id, mcp_view_cart)
    for item in cart.get("items", []):
        _invoke_tool(user_id, mcp_add_to_cart, item["dish_id"], 0, operation="set")
    return _invoke_tool(user_id, mcp_view_cart)


def _candidate_is_allowed(profile: UserProfile, dish: Dish, diet: str, allergen_set: set[str], unknown_blocking: set[str] | None = None) -> bool:
    if diet == "veg" and dish.veg_type != "veg":
        return False
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return False
    if diet == "jain" and (dish.veg_type != "veg" or not dish.jain_friendly):
        return False
    known = {commerce.normalize_allergen(a) for a in (dish.allergens or [])}
    if allergen_set.intersection(known):
        return False
    profile_allergies = {commerce.normalize_allergen(value) for value in (profile.allergens or [])}
    if (profile_allergies | (unknown_blocking or set())) and dish.allergens is None:
        return False
    return True


def _first_order_preview(db: Session, user_id: str, conversation: Conversation, dish: Dish, quantity: int, max_total: int, tool_log: list[dict[str, Any]], *, high_value_approved: bool = False) -> dict[str, Any]:
    _call(tool_log, "add_to_cart", f"Added {quantity} × {dish.name}")
    cart = _invoke_tool(user_id, mcp_add_to_cart, dish.id, quantity, max_total=max_total)
    preview = _invoke_tool(user_id, mcp_preview_order, high_value_approved=high_value_approved)
    _call(tool_log, "preview_order", f"Preview ready for ₹{preview['total_rupees']}")
    conversation.state = {"pending_order_confirmation": preview["confirmation_id"], "last_dish_id": dish.id, "last_dish_name": dish.name, "session_cart_id": cart["cart_id"]}
    db.commit()
    return preview


def _recommendation_payload(dish: Dish, restaurant: Restaurant, eta: int) -> dict[str, Any]:
    is_open = commerce.restaurant_is_open(restaurant)
    return {
        "dish": {"id": dish.id, "name": dish.name, "price_rupees": dish.price_rupees, "veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly, "allergens": dish.allergens or [], "spice_level": dish.spice_level, "prep_minutes": dish.prep_minutes, "rating": dish.rating},
        "restaurant": {"id": restaurant.id, "name": restaurant.name, "cuisine": restaurant.cuisine, "rating": restaurant.rating, "eta_minutes": eta, "is_open": is_open},
    }


def _base_dish_name(name: str) -> str:
    return re.sub(r"\s+\((?:combo|large|regular|special|premium)\)$", "", name, flags=re.I).strip().lower()


def _is_catalog_options_question(text: str) -> bool:
    return bool(re.search(r"\b(?:options?|choices?|alternatives?|what\s+do\s+you\s+have|what\s+(?:is|isn't)\s+available)\b", text, re.I))


def _catalog_tokens_match(db: Session, city: str, tokens: set[str]) -> bool:
    if not tokens:
        return False
    token_conditions = [Dish.name.ilike(f"%{token}%") for token in tokens]
    matching_dish_id = db.scalar(
        select(Dish.id).join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.city.ilike(city), or_(*token_conditions)).limit(1)
    )
    return matching_dish_id is not None


def _closed_catalog_options(
    db: Session,
    user_id: str,
    profile: UserProfile,
    *,
    lower: str,
    cuisine: str | None,
    tokens: set[str],
    diet: str,
    allergens: set[str],
    unknown_allergens: set[str],
    quantity: int,
    budget: int,
    has_budget: bool,
    max_eta: int | None,
    min_spice: int | None,
    max_spice: int | None,
    meal: str | None,
    tool_log: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Find safe catalog matches at venues closed by their listed hours, without ordering them."""
    if max_eta is not None:
        return []
    if tokens and not _catalog_tokens_match(db, profile.city, tokens):
        return []
    effective_budget = min(profile.budget_rupees, budget) if has_budget else profile.budget_rupees
    restaurant_result = _invoke_tool(
        user_id,
        mcp_search_restaurants,
        city=profile.city,
        cuisine=cuisine,
        max_total=max(1, effective_budget // max(1, quantity)),
        open_now=False,
        limit=50,
    )
    _call(tool_log, "search_restaurants", f"Checked {profile.city} catalog for restaurants closed right now")
    restaurant_ids = {row["id"] for row in restaurant_result.get("restaurants", [])}
    rows = db.scalars(select(Restaurant).where(Restaurant.id.in_(restaurant_ids), Restaurant.city.ilike(profile.city))).all() if restaurant_ids else []
    requested_restaurant = next((restaurant for restaurant in rows if restaurant.name.lower() in lower), None)
    closed_rows = [
        restaurant for restaurant in rows
        if restaurant.is_open and not commerce.restaurant_is_open(restaurant)
        and (not cuisine or cuisine.lower() in restaurant.cuisine.lower())
        and (requested_restaurant is None or restaurant.id == requested_restaurant.id)
    ]
    if closed_rows and (tokens or meal):
        closed_ids = {restaurant.id for restaurant in closed_rows}
        matching_restaurant_ids = {
            dish.restaurant_id
            for dish in db.scalars(select(Dish).where(Dish.restaurant_id.in_(closed_ids))).all()
            if (not tokens or tokens.intersection(set(re.findall(r"[a-z]+", dish.name.lower()))))
            and (not meal or _dish_matches_meal(dish.name, meal))
        }
        closed_rows = [restaurant for restaurant in closed_rows if restaurant.id in matching_restaurant_ids]
    if not closed_rows:
        return []

    candidates: list[tuple[float, Dish, Restaurant]] = []
    for restaurant in closed_rows:
        menu = _invoke_tool(user_id, mcp_get_menu, restaurant.id, limit=100)
        _call(tool_log, "get_menu", f"Checked {restaurant.name}'s menu for later availability")
        for row in menu.get("dishes", []):
            dish = db.get(Dish, row["id"])
            if dish is None or not _candidate_is_allowed(profile, dish, diet, allergens, unknown_allergens):
                continue
            name_words = set(re.findall(r"[a-z]+", dish.name.lower()))
            if tokens and not tokens.intersection(name_words):
                continue
            if meal == "breakfast" and not _dish_matches_meal(dish.name, meal):
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue
            if max_spice is not None and dish.spice_level > max_spice:
                continue
            if dish.price_rupees * quantity > effective_budget:
                continue
            score = dish.rating + restaurant.rating * 0.25
            score += len(tokens.intersection(name_words)) * 3
            if meal and _dish_matches_meal(dish.name, meal):
                score += 8
            candidates.append((score, dish, restaurant))

    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    options: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for _, dish, restaurant in candidates:
        base_name = _base_dish_name(dish.name)
        if base_name in seen_names:
            continue
        seen_names.add(base_name)
        option = _recommendation_payload(dish, restaurant, 0)
        option["restaurant"]["eta_minutes"] = None
        option["restaurant"]["is_open"] = False
        option["restaurant"]["open_hours"] = restaurant.open_hours or None
        option["restaurant"]["availability_label"] = f"Closed now · hours {restaurant.open_hours}" if restaurant.open_hours else "Closed now"
        options.append(option)
        if len(options) >= 3:
            break
    return options


def _closed_catalog_message(city: str, options: list[dict[str, Any]], language: str = "en") -> str:
    if language == "hinglish":
        intro = f"{city} ke catalog mein ye matching dishes mile, lekin restaurants abhi band hain. Open hone tak main inhe cart mein add nahi kar sakta."
        closing = "Kya main abhi open kisi aur restaurant mein search karun?"
    else:
        intro = f"I found these matches in the {city} menu data, but the restaurants are closed right now. I can't add them until one opens."
        closing = "Would you like me to search for something open now?"
    lines = [
        f"{index}. {option['dish']['name']} — {option['restaurant']['name']} · ₹{option['dish']['price_rupees']} · {option['restaurant']['availability_label']}"
        for index, option in enumerate(options, start=1)
    ]
    return "\n".join([intro, *lines, closing])


def _closed_catalog_result(
    db: Session,
    user_id: str,
    conversation: Conversation,
    state: dict[str, Any],
    profile: UserProfile,
    options: list[dict[str, Any]],
    tool_log: list[dict[str, Any]],
    language: str = "en",
) -> dict[str, Any]:
    state["pending_closed_menu_options"] = options
    state.pop("pending_alternative_choices", None)
    conversation.state = state
    db.commit()
    return {
        "session_id": conversation.id,
        "text": _closed_catalog_message(profile.city, options, language),
        "tool_calls": tool_log,
        "catalog_options": options,
        "cart": _invoke_tool(user_id, mcp_view_cart),
        "order": None,
        "clarification_required": True,
    }


def handle_chat(db: Session, user_id: str, message: str, session_id: str | None = None, language: str = "en") -> dict[str, Any]:
    text = normalize_food_terms(normalize_hinglish(message) if language == "hinglish" else message.strip())
    if not text:
        raise commerce.CommerceError("VALIDATION_ERROR", "Enter a food request to continue.")
    conversation = _conversation(db, user_id, session_id)
    state = dict(conversation.state or {})
    log: list[dict[str, Any]] = []
    lower = text.lower().strip().rstrip(".! ")
    consent = normalize_confirmation(text)
    profile = commerce.profile_for(db, user_id)
    confirmed_high_value_request = False

    option_match = re.fullmatch(r"(?:choose|pick|select)\s+option\s+(\d+)(?:\s+instead)?", lower)
    pending_options = state.get("pending_alternative_choices") or []
    if option_match and pending_options:
        option_index = int(option_match.group(1)) - 1
        if option_index < 0 or option_index >= len(pending_options):
            return {"session_id": conversation.id, "text": f"Please choose an option from 1 to {len(pending_options)}.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}
        option = pending_options[option_index]
        dish = db.get(Dish, option["dish_id"])
        restaurant = db.get(Restaurant, option["restaurant_id"])
        allergens = set(option.get("allergens") or [])
        diet = option.get("diet", profile.diet)
        quantity = int(option.get("quantity", 1))
        max_total = int(option.get("max_total", profile.budget_rupees))
        max_eta = option.get("max_eta")
        min_spice = option.get("min_spice")
        max_spice = option.get("max_spice")
        valid = bool(
            dish and restaurant and dish.restaurant_id == restaurant.id
            and restaurant.city.lower() == profile.city.lower() and commerce.restaurant_is_open(restaurant)
            and commerce.dish_eligibility(profile, dish)[0]
            and _candidate_is_allowed(profile, dish, diet, allergens, set(option.get("unknown_allergens") or []))
            and (max_eta is None or commerce.eta_minutes(profile, restaurant, dish.prep_minutes) <= max_eta)
            and (min_spice is None or dish.spice_level >= min_spice)
            and (max_spice is None or dish.spice_level <= max_spice)
            and dish.price_rupees * quantity <= max_total
        )
        if not valid:
            state.pop("pending_alternative_choices", None)
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": "That option is no longer available within your current preferences. Please search again for fresh choices.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}
        total = dish.price_rupees * quantity
        if total > 2000:
            state["pending_high_value"] = {"dish_id": dish.id, "quantity": quantity, "total_rupees": total, "replace_cart": True}
            state.pop("pending_alternative_choices", None)
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": f"This option totals ₹{total}. Confirm that I should prepare its full preview. I will still wait for a separate confirmation before placing an order.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False, "high_value_confirmation_required": True}
        _clear_cart_with_mcp(user_id)
        preview = _first_order_preview(db, user_id, conversation, dish, quantity, max_total, log)
        recommendation = _recommendation_payload(dish, restaurant, commerce.eta_minutes(profile, restaurant, dish.prep_minutes))
        return {"session_id": conversation.id, "text": f"I switched to {dish.name} at {restaurant.name}. Review the new cart preview at ₹{preview['total_rupees']} and confirm if you want to place it.", "tool_calls": log, "recommendation": recommendation, "cart": _invoke_tool(user_id, mcp_view_cart), "preview": preview, "order": None, "clarification_required": False}

    requested_city = next((
        city for alias, city in SUPPORTED_CITIES.items()
        if lower.strip() == alias or re.search(rf"\b(?:in|near|around|from|to)\s+{re.escape(alias)}\b|\bdeliver(?:y)?\s+(?:to|in)\s+{re.escape(alias)}\b", lower)
    ), None)
    if requested_city and requested_city.lower() != profile.city.lower():
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"Your delivery profile is set to {profile.city}, while you asked for {requested_city}. Update your delivery city in Preferences before I search there.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    if consent in YES_WORDS and state.get("pending_high_value_request"):
        pending_request = state.pop("pending_high_value_request")
        text = pending_request["message"]
        lower = text.lower().strip().rstrip(".! ")
        consent = normalize_confirmation(text)
        confirmed_high_value_request = True

    if consent in AMBIGUOUS_CONFIRMATION_WORDS and (
        state.get("pending_order_confirmation") or state.get("pending_high_value") or state.get("pending_high_value_request") or state.get("pending_high_value_cart")
    ):
        if state.get("pending_order_confirmation"):
            message_text = "I'm glad it looks good. Would you like me to place this order? Reply ‘yes, place the order’ or ‘no, don't place it’."
        else:
            message_text = "I'm glad it looks good. Should I prepare the full order preview? You will still review it and confirm placement separately."
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": message_text, "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    if consent in NO_WORDS and (state.get("pending_high_value") or state.get("pending_order_confirmation") or state.get("pending_high_value_request") or state.get("pending_high_value_cart")):
        state.pop("pending_high_value", None)
        state.pop("pending_order_confirmation", None)
        state.pop("pending_high_value_request", None)
        state.pop("pending_high_value_cart", None)
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": "Understood. I left the order unplaced. You can ask me to change the cart or find something else.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False}

    if consent in YES_WORDS and state.get("pending_high_value_cart"):
        state.pop("pending_high_value_cart", None)
        try:
            preview = _invoke_tool(user_id, mcp_preview_order, high_value_approved=True)
        except commerce.CommerceError as error:
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": f"I couldn't prepare that preview. {error.message}", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False}
        _call(log, "preview_order", f"Preview ready for ₹{preview['total_rupees']}")
        state["pending_order_confirmation"] = preview["confirmation_id"]
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"Thanks. The high-value total is approved for review. Check the ₹{preview['total_rupees']} preview and reply yes to place it.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "preview": preview, "order": None, "clarification_required": False}

    if consent in YES_WORDS and state.get("pending_high_value"):
        pending = state.pop("pending_high_value")
        dish = db.get(Dish, pending["dish_id"])
        if dish is None:
            conversation.state = state
            db.commit()
            raise commerce.CommerceError("ITEM_UNAVAILABLE", "That item is no longer available. Search again.")
        if pending.get("replace_cart"):
            _clear_cart_with_mcp(user_id)
        preview = _first_order_preview(db, user_id, conversation, dish, pending["quantity"], pending["total_rupees"], log, high_value_approved=True)
        return {"session_id": conversation.id, "text": f"Thanks. The high-value amount is approved for review. Please check the full cart preview at ₹{preview['total_rupees']} and reply yes to place it.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "preview": preview, "order": None, "clarification_required": False}

    if consent in YES_WORDS and state.get("pending_order_confirmation"):
        _call(log, "place_order", "Submitting the confirmed order")
        order = _invoke_tool(user_id, mcp_place_order, state["pending_order_confirmation"])
        conversation.state = {"last_dish_id": state.get("last_dish_id"), "last_dish_name": state.get("last_dish_name"), "last_order_id": order["order_id"]}
        db.commit()
        return {"session_id": conversation.id, "text": f"Order {order['order_id']} is placed. It is currently {order['status'].replace('_', ' ').lower()} and estimated in {order['eta_minutes']} minutes.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": order, "clarification_required": False}

    if state.get("pending_order_confirmation"):
        state.pop("pending_order_confirmation", None)
        state.pop("pending_alternative_choices", None)
    if state.get("pending_high_value"):
        state.pop("pending_high_value", None)
    state.pop("pending_high_value_request", None)
    state.pop("pending_high_value_cart", None)

    pending_closed_options = state.get("pending_closed_menu_options")
    if pending_closed_options and _is_catalog_options_question(lower):
        return _closed_catalog_result(db, user_id, conversation, state, profile, pending_closed_options, log, language)
    if pending_closed_options and re.fullmatch(r"(?:choose|pick|select)\s+option\s+\d+(?:\s+instead)?", lower):
        return {
            "session_id": conversation.id,
            "text": "Those menu matches are from restaurants that are closed right now, so I can't add one to your cart. Ask me to check again when they open, or tell me another dish to find somewhere open.",
            "tool_calls": log,
            "catalog_options": pending_closed_options,
            "cart": _invoke_tool(user_id, mcp_view_cart),
            "order": None,
            "clarification_required": True,
        }
    if pending_closed_options:
        state.pop("pending_closed_menu_options", None)
        conversation.state = state
        db.commit()

    if lower in {"track", "track my order", "where is my order", "order status"} and state.get("last_order_id"):
        _call(log, "track_order", f"Looking up {state['last_order_id']}")
        order = _invoke_tool(user_id, mcp_track_order, state["last_order_id"])
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"Order {order['order_id']} is {order['status'].replace('_', ' ').lower()}.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": order, "clarification_required": False}

    if re.search(r"\b(something nice|something good|surprise me|anything)\b", lower) or lower in {"i am hungry", "food", "something"}:
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": "What kind of meal sounds good, and do you have a budget or dietary preference for it?", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    quantity_match = re.fullmatch(r"(?:make it|make that)\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})", lower)
    if quantity_match:
        quantity = _parse_quantity(lower, default=2)
        try:
            cart_state, current_cart, dish_id = _set_single_cart_quantity(db, user_id, quantity)
        except commerce.CommerceError as error:
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": f"I couldn't update the cart. {error.message}", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False}
        if cart_state != "updated" or not dish_id:
            prompt = (
                "Your cart has more than one item. Which item should I set to that quantity? I left the cart unchanged."
                if cart_state == "multiple"
                else "I don't have one selected cart item to change. Tell me which dish and how many you'd like."
            )
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": prompt, "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}
        dish = db.get(Dish, dish_id)
        if not dish:
            raise commerce.CommerceError("ITEM_UNAVAILABLE", "That dish is no longer available.")
        try:
            if current_cart["total_rupees"] > 2000:
                state["pending_high_value_cart"] = {"cart_total": current_cart["total_rupees"]}
                conversation.state = state
                db.commit()
                return {"session_id": conversation.id, "text": f"This cart totals ₹{current_cart['total_rupees']}, above ₹2,000. Confirm that I should prepare the full preview. I will still ask before placing the order.", "tool_calls": log, "cart": current_cart, "order": None, "clarification_required": False, "high_value_confirmation_required": True}
            preview = _invoke_tool(user_id, mcp_preview_order)
        except commerce.CommerceError as error:
            return {"session_id": conversation.id, "text": f"I couldn't update the cart. {error.message}", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False}
        _call(log, "preview_order", f"Preview ready for ₹{preview['total_rupees']}")
        state.update({"pending_order_confirmation": preview["confirmation_id"], "last_dish_id": dish.id, "last_dish_name": dish.name})
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"I changed the cart to {quantity} × {dish.name}. Review the ₹{preview['total_rupees']} preview and reply yes to place the order.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "preview": preview, "order": None, "clarification_required": False}

    if "usual" in lower:
        previous_orders = db.scalars(select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()).limit(20)).all()
        restaurant_hint = next((r for r in db.scalars(select(Restaurant).where(Restaurant.city.ilike(profile.city))).all() if r.name.lower() in lower), None)
        selected_order = next((order for order in previous_orders if restaurant_hint is None or order.restaurant_id == restaurant_hint.id), None)
        if selected_order:
            old_item = db.scalar(select(OrderItem).where(OrderItem.order_id == selected_order.id).order_by(OrderItem.quantity.desc()))
            dish = db.get(Dish, old_item.dish_id) if old_item else None
            if dish and commerce.dish_eligibility(profile, dish)[0]:
                quantity = old_item.quantity if old_item else 1
                restaurant = db.get(Restaurant, dish.restaurant_id)
                total = dish.price_rupees * quantity
                if total > 2000:
                    state["pending_high_value"] = {"dish_id": dish.id, "quantity": quantity, "total_rupees": total}
                    conversation.state = state
                    db.commit()
                    return {"session_id": conversation.id, "text": f"Your usual from {restaurant.name} would total ₹{total}. Confirm that I should prepare the full preview. I will wait again before placement.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "high_value_confirmation_required": True}
                preview = _first_order_preview(db, user_id, conversation, dish, quantity, profile.budget_rupees, log)
                _call(log, "preference_memory", f"Matched a previous order from {restaurant.name}")
                return {"session_id": conversation.id, "text": f"Based on your past order, your usual from {restaurant.name} is {dish.name}. Review the ₹{preview['total_rupees']} preview and reply yes to place it.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "preview": preview, "order": None, "clarification_required": False}
        return {"session_id": conversation.id, "text": "I don't have a previous order to use as your usual yet. Tell me a dish and I'll remember it for next time.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    quantity = _parse_quantity(lower)
    budget, has_budget = _parse_budget(lower, profile.budget_rupees)
    if quantity >= 10 and not has_budget and not confirmed_high_value_request:
        state["pending_high_value_request"] = {"message": text}
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"A request for {quantity} portions may exceed ₹2,000. Confirm that I should prepare the request and full preview. I will ask you again before placing any order.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False, "high_value_confirmation_required": True}
    swap_match = re.search(r"\b(?:swap|replace|change)\b.*?\b(?:for|with)\b(.*)$", lower)
    is_swap = swap_match is not None
    max_eta = _parse_eta(lower)
    diet = _effective_diet(lower, profile.diet)
    allergens = {commerce.normalize_allergen(a) for a in (profile.allergens or [])} | _requested_allergens(lower)
    unknown_allergens = {commerce.normalize_allergen(a) for a in (profile.allergens or [])} | _requested_allergy_risks(lower)
    max_spice = 2 if "less spicy" in lower or "mild" in lower else None
    min_spice = 4 if "spicy" in lower and max_spice is None else None
    meal = _meal_intent(lower)
    cuisine = _cuisine_hint(lower)
    if cuisine == "Biryani" and not re.search(r"\b(?:biryani restaurant|biryani place|biryani cuisine)\b", lower):
        cuisine = None
    tokens = _specific_tokens(swap_match.group(1)) if swap_match else _specific_tokens(lower)
    restaurants_result = _invoke_tool(user_id, mcp_search_restaurants, city=profile.city, cuisine=cuisine, max_eta_minutes=max_eta, open_now=True, limit=50)
    _call(log, "search_restaurants", f"Searched {restaurants_result['applied_constraints']['city']} restaurants")

    restaurant_ids = {row["id"] for row in restaurants_result["restaurants"]}
    restaurant_rows = db.scalars(select(Restaurant).where(Restaurant.id.in_(restaurant_ids), Restaurant.city.ilike(profile.city))).all()
    restaurant_rows = [restaurant for restaurant in restaurant_rows if commerce.restaurant_is_open(restaurant)]
    requested_restaurant = next((r for r in restaurant_rows if r.name.lower() in lower), None)
    if requested_restaurant:
        restaurant_rows = [requested_restaurant]
    if cuisine:
        restaurant_rows = [r for r in restaurant_rows if cuisine.lower() in r.cuisine.lower()]
    if not restaurant_rows:
        closed_options = _closed_catalog_options(
            db, user_id, profile, lower=lower, cuisine=cuisine, tokens=tokens, diet=diet,
            allergens=allergens, unknown_allergens=unknown_allergens, quantity=quantity,
            budget=budget, has_budget=has_budget, max_eta=max_eta, min_spice=min_spice,
            max_spice=max_spice, meal=meal, tool_log=log,
        )
        if closed_options:
            return _closed_catalog_result(db, user_id, conversation, state, profile, closed_options, log, language)
        return {"session_id": conversation.id, "text": f"I couldn't find an open {cuisine or ''} restaurant in {profile.city}. Want to try another cuisine or city?", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    candidates: list[tuple[float, Dish, Restaurant, int]] = []
    for restaurant in restaurant_rows:
        menu = _invoke_tool(user_id, mcp_get_menu, restaurant.id, limit=100)
        _call(log, "get_menu", f"Checked {restaurant.name}'s menu")
        for row in menu["dishes"]:
            dish = db.get(Dish, row["id"])
            if dish is None or not _candidate_is_allowed(profile, dish, diet, allergens, unknown_allergens):
                continue
            if min_spice and dish.spice_level < min_spice:
                continue
            if max_spice and dish.spice_level > max_spice:
                continue
            meal_match = _dish_matches_meal(dish.name, meal)
            if meal == "breakfast" and not meal_match:
                continue
            eta = commerce.eta_minutes(profile, restaurant, dish.prep_minutes)
            if max_eta is not None and eta > max_eta:
                continue
            total = dish.price_rupees * quantity
            effective_budget = min(profile.budget_rupees, budget) if has_budget else profile.budget_rupees
            if total > effective_budget:
                continue
            name_words = set(re.findall(r"[a-z]+", dish.name.lower()))
            restaurant_words = set(re.findall(r"[a-z]+", restaurant.name.lower()))
            score = dish.rating + restaurant.rating * 0.25 + dish.spice_level * (0.12 if min_spice else 0)
            overlap = tokens.intersection(name_words)
            score += len(overlap) * 3.0
            if requested_restaurant and restaurant.id == requested_restaurant.id:
                score += 8
            if cuisine and cuisine.lower() in restaurant.cuisine.lower():
                score += 4
            if tokens.intersection(restaurant_words):
                score += 5
            if "light" in lower:
                score -= dish.spice_level * 0.15
            if meal_match:
                score += 8 if meal == "breakfast" else 9
            elif meal in {"lunch", "dinner"}:
                score -= 3
            candidates.append((score, dish, restaurant, eta))

    if tokens:
        matching_tokens = {
            token
            for token in tokens
            if any(token in set(re.findall(r"[a-z]+", dish.name.lower())) for _, dish, _, _ in candidates)
        }
        if matching_tokens:
            candidates = [
                candidate
                for candidate in candidates
                if matching_tokens.intersection(set(re.findall(r"[a-z]+", candidate[1].name.lower())))
            ]
        else:
            closed_options = _closed_catalog_options(
                db, user_id, profile, lower=lower, cuisine=cuisine, tokens=tokens, diet=diet,
                allergens=allergens, unknown_allergens=unknown_allergens, quantity=quantity,
                budget=budget, has_budget=has_budget, max_eta=max_eta, min_spice=min_spice,
                max_spice=max_spice, meal=meal, tool_log=log,
            )
            if closed_options:
                return _closed_catalog_result(db, user_id, conversation, state, profile, closed_options, log, language)
            response = "I couldn't find that exact dish in the currently open menus. I haven't added a different item. Would you like a similar dish from the available menu?"
            if meal == "breakfast":
                response = "I couldn't find that exact breakfast dish in the currently open menus. I haven't added a different item. Would you like another available breakfast option?"
            conversation.state = state
            db.commit()
            return {"session_id": conversation.id, "text": response, "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    if not candidates:
        closed_options = _closed_catalog_options(
            db, user_id, profile, lower=lower, cuisine=cuisine, tokens=tokens, diet=diet,
            allergens=allergens, unknown_allergens=unknown_allergens, quantity=quantity,
            budget=budget, has_budget=has_budget, max_eta=max_eta, min_spice=min_spice,
            max_spice=max_spice, meal=meal, tool_log=log,
        )
        if closed_options:
            return _closed_catalog_result(db, user_id, conversation, state, profile, closed_options, log, language)
        hint = "a breakfast option within your profile and budget" if meal == "breakfast" else "your allergy and diet restrictions" if allergens or diet in {"veg", "jain", "eggetarian"} else "the requested price or delivery-time limit"
        response = f"I couldn't find a verified match within {hint}. I won't add an unverified dish. Would you like me to broaden the search or offer a different dish?"
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": response, "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": True}

    candidates.sort(key=lambda row: row[0], reverse=True)
    _, dish, restaurant, eta = candidates[0]
    alternative_rows = []
    seen_dish_names = {_base_dish_name(dish.name)}
    for candidate in candidates[1:]:
        _, alternative_dish, alternative_restaurant, alternative_eta = candidate
        base_name = _base_dish_name(alternative_dish.name)
        if base_name in seen_dish_names or alternative_dish.price_rupees * quantity > 2000:
            continue
        seen_dish_names.add(base_name)
        alternative_rows.append((alternative_dish, alternative_restaurant, alternative_eta))
        if len(alternative_rows) == 3:
            break
    total = dish.price_rupees * quantity
    if total > 2000 and not confirmed_high_value_request:
        state["pending_high_value"] = {"dish_id": dish.id, "quantity": quantity, "total_rupees": total}
        conversation.state = state
        db.commit()
        return {"session_id": conversation.id, "text": f"This request would be a high-value order. The selected cart estimate is ₹{total}. Confirm that I should prepare the full preview. I will still wait for a separate confirmation before placing it.", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False, "high_value_confirmation_required": True}

    current_cart = _invoke_tool(user_id, mcp_view_cart)
    if is_swap and current_cart["items"]:
        _clear_cart_with_mcp(user_id)
        current_cart = _invoke_tool(user_id, mcp_view_cart)
    if current_cart["items"] and current_cart["restaurant"] and current_cart["restaurant"]["id"] != restaurant.id:
        return {"session_id": conversation.id, "text": f"Your cart has items from {current_cart['restaurant']['name']}. Should I clear it before adding {dish.name} from {restaurant.name}?", "tool_calls": log, "cart": current_cart, "order": None, "clarification_required": True}
    try:
        cart_limit = min(profile.budget_rupees, budget) if has_budget else profile.budget_rupees
        preview = _first_order_preview(db, user_id, conversation, dish, quantity, cart_limit, log, high_value_approved=confirmed_high_value_request)
    except commerce.CommerceError as error:
        return {"session_id": conversation.id, "text": f"I found {dish.name}, but couldn't add it. {error.message}", "tool_calls": log, "cart": _invoke_tool(user_id, mcp_view_cart), "order": None, "clarification_required": False}
    response = f"I found {dish.name} at {restaurant.name}. It is {dish.veg_type}, spice level {dish.spice_level}/5, ₹{dish.price_rupees} each, with an estimated delivery time of {eta} minutes. Review the cart preview at ₹{preview['total_rupees']} and reply yes to place the order."
    if allergens:
        labels = ", ".join(sorted(allergens)).replace("_", " ")
        response = f"I checked your {labels} restriction and filtered unsafe matches. This is a safe alternative. {response}"
    if total > budget and not has_budget:
        response += f" This is above your usual ₹{budget} budget, so review the total carefully."
    recommendation = _recommendation_payload(dish, restaurant, eta)
    alternatives = [_recommendation_payload(alt_dish, alt_restaurant, alt_eta) for alt_dish, alt_restaurant, alt_eta in alternative_rows]
    max_total = min(profile.budget_rupees, budget) if has_budget else profile.budget_rupees
    state["pending_alternative_choices"] = [
        {
            "dish_id": alt_dish.id,
            "restaurant_id": alt_restaurant.id,
            "quantity": quantity,
            "max_total": max_total,
            "diet": diet,
            "allergens": sorted(allergens),
            "unknown_allergens": sorted(unknown_allergens),
            "max_eta": max_eta,
            "min_spice": min_spice,
            "max_spice": max_spice,
        }
        for alt_dish, alt_restaurant, _ in alternative_rows
    ]
    updated_cart = _invoke_tool(user_id, mcp_view_cart)
    state.update({"pending_order_confirmation": preview["confirmation_id"], "last_dish_id": dish.id, "last_dish_name": dish.name, "session_cart_id": updated_cart["cart_id"]})
    conversation.state = state
    db.commit()
    return {"session_id": conversation.id, "text": response, "tool_calls": log, "recommendation": recommendation, "alternatives": alternatives, "cart": updated_cart, "preview": preview, "order": None, "clarification_required": False}
