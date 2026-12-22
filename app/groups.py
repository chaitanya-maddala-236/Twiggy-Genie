from __future__ import annotations

import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from . import commerce
from .db import Dish, GroupItem, GroupMember, GroupOrder, Restaurant, User


def _get_group(db: Session, share_code: str) -> GroupOrder:
    group = db.execute(
        select(GroupOrder)
        .options(joinedload(GroupOrder.items).joinedload(GroupItem.dish), joinedload(GroupOrder.items).joinedload(GroupItem.user), joinedload(GroupOrder.members).joinedload(GroupMember.user), joinedload(GroupOrder.restaurant))
        .where(GroupOrder.share_code == share_code.upper())
    ).unique().scalar_one_or_none()
    if group is None:
        raise commerce.CommerceError("GROUP_NOT_FOUND", "That group order link could not be found.", 404)
    return group


def create_group(db: Session, user_id: str, title: str = "Group order") -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise commerce.CommerceError("UNAUTHENTICATED", "Sign in to start a group order.", 401)
    code = secrets.token_urlsafe(6).replace("-", "A").replace("_", "B").upper()[:8]
    group = GroupOrder(share_code=code, owner_id=user_id, title=(title.strip() or "Group order")[:120])
    group.members.append(GroupMember(user_id=user_id))
    db.add(group)
    db.commit()
    return get_group(db, code)


def join_group(db: Session, user_id: str, share_code: str) -> dict[str, Any]:
    group = _get_group(db, share_code)
    if group.status != "OPEN":
        raise commerce.CommerceError("GROUP_CLOSED", "This group order is closed.")
    if not any(member.user_id == user_id for member in group.members):
        group.members.append(GroupMember(user_id=user_id))
        db.commit()
    return get_group(db, share_code)


def get_group(db: Session, share_code: str, user_id: str | None = None) -> dict[str, Any]:
    group = _get_group(db, share_code)
    if user_id and not any(member.user_id == user_id for member in group.members):
        raise commerce.CommerceError("GROUP_MEMBERSHIP_REQUIRED", "Join this group to view its shared cart.", 403)
    total = sum(item.quantity * item.unit_price_rupees for item in group.items)
    return {
        "share_code": group.share_code,
        "title": group.title,
        "status": group.status,
        "owner_id": group.owner_id,
        "restaurant": {"id": group.restaurant.id, "name": group.restaurant.name, "city": group.restaurant.city} if group.restaurant else None,
        "members": [{"user_id": member.user_id, "display_name": member.user.display_name} for member in group.members],
        "items": [{"dish_id": item.dish_id, "name": item.dish.name, "restaurant_id": item.dish.restaurant_id, "quantity": item.quantity, "unit_price_rupees": item.unit_price_rupees, "line_total_rupees": item.quantity * item.unit_price_rupees, "added_by": item.user.display_name} for item in group.items],
        "total_rupees": total,
        "member_count": len(group.members),
    }


def add_group_item(db: Session, user_id: str, share_code: str, dish_id: str, quantity: int) -> dict[str, Any]:
    if quantity < 1 or quantity > 20:
        raise commerce.CommerceError("VALIDATION_ERROR", "Quantity must be between 1 and 20.")
    group = _get_group(db, share_code)
    if group.status != "OPEN":
        raise commerce.CommerceError("GROUP_CLOSED", "This group order is closed.")
    if not any(member.user_id == user_id for member in group.members):
        raise commerce.CommerceError("GROUP_MEMBERSHIP_REQUIRED", "Join this group before adding an item.", 403)
    profile = commerce.profile_for(db, user_id)
    dish = db.scalar(select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id))
    if dish is None:
        raise commerce.CommerceError("NOT_FOUND", "That dish could not be found.", 404)
    if not commerce.restaurant_is_open(dish.restaurant):
        raise commerce.CommerceError("RESTAURANT_CLOSED", "This restaurant is closed and cannot accept group items.")
    eligible, _ = commerce.dish_eligibility(profile, dish)
    if not eligible:
        raise commerce.CommerceError("RESTRICTION_VIOLATION", "This dish does not meet your profile restrictions.")
    if group.restaurant_id and group.restaurant_id != dish.restaurant_id:
        raise commerce.CommerceError("CART_RESTAURANT_CONFLICT", "This group is already ordering from another restaurant.")
    group.restaurant_id = dish.restaurant_id
    existing = next((item for item in group.items if item.user_id == user_id and item.dish_id == dish_id), None)
    if existing:
        existing.quantity = min(20, existing.quantity + quantity)
    else:
        group.items.append(GroupItem(user_id=user_id, dish_id=dish.id, quantity=quantity, unit_price_rupees=dish.price_rupees))
    db.commit()
    return get_group(db, share_code, user_id)


def remove_group_item(db: Session, user_id: str, share_code: str, dish_id: str) -> dict[str, Any]:
    group = _get_group(db, share_code)
    item = next((item for item in group.items if item.dish_id == dish_id and (item.user_id == user_id or group.owner_id == user_id)), None)
    if item is None:
        raise commerce.CommerceError("NOT_FOUND", "That removable item could not be found.", 404)
    group.items.remove(item)
    if not group.items:
        group.restaurant_id = None
    db.commit()
    return get_group(db, share_code, user_id)


def checkout_group(db: Session, user_id: str, share_code: str) -> dict[str, Any]:
    group = _get_group(db, share_code)
    if group.owner_id != user_id:
        raise commerce.CommerceError("GROUP_OWNER_REQUIRED", "Only the group host can prepare checkout.", 403)
    if group.status != "OPEN" or not group.items:
        raise commerce.CommerceError("GROUP_EMPTY", "Add items before preparing checkout.")
    cart = commerce.get_active_cart(db, user_id)
    if cart.items:
        raise commerce.CommerceError("CART_NOT_EMPTY", "Clear your personal cart before loading the group order.")
    total = sum(item.quantity * item.unit_price_rupees for item in group.items)
    commerce.clear_cart(db, user_id)
    for index, item in enumerate(group.items):
        commerce.add_to_cart(db, user_id, item.dish_id, item.quantity, max_total=total)
    group.status = "CHECKOUT"
    db.commit()
    return {"group": get_group(db, share_code, user_id), "cart": commerce.serialize_cart(db, user_id), "high_value_confirmation_required": total > 2000}
