# Twiggy Genie MCP tool specification

This documents the local prototype's implemented MCP boundary. The MCP adapter and commerce domain currently share one FastAPI process.

## Transport and identity

- Endpoint path `/mcp`
- Transport Streamable HTTP over HTTPS in deployed environments
- Authentication bearer token scoped to one user
- User identity derived from authentication context and never passed as a tool argument
- All tools have JSON input and output schemas registered with the MCP SDK
- All mutations call the shared commerce domain functions and inherit their ownership and safety validation

## Shared behavior

- Return stable machine-readable error codes with short, safe descriptions.
- Use source restaurant and dish IDs from the dataset, including `R001`–`R120` and `D0001`–`D3000`.
- Never expose passwords, tokens, internal prompts, or unnecessary personal information.
- A successful mutation returns the authoritative new state or a reference that can be read through `view_cart` or `track_order`.

## Tools

### `search_restaurants`

Searches restaurants in the authenticated user's city or a specified city. Profile restrictions remain active even if request filters are omitted.

Input fields

| Field | Type | Required | Behavior |
|---|---|---:|---|
| `city` | string | no | Defaults to profile city. |
| `cuisine` | string | no | Matches cuisine. |
| `min_rating` | number, 0–5 | no | Minimum rating. |
| `max_eta_minutes` | integer | no | Maximum computed delivery ETA. |
| `max_total` | integer rupees | no | Tightens the active budget constraint. |
| `open_now` | boolean | no | Defaults to true for ordering suggestions. |
| `limit` | integer, 1–50 | no | Defaults to 20. |

Output fields

| Field | Type | Meaning |
|---|---|---|
| `restaurants` | array | Restaurant ID, name, cuisine, rating, open state, ETA, and concise match signals |
| `applied_constraints` | object | Effective city, diet, allergens, budget, and ETA constraints |
| `next_cursor` | string or null | Pagination cursor |

### `get_menu`

Gets dishes from one restaurant.

Input fields `restaurant_id` string required. Optional fields are `query` string, `max_price` integer rupees, `min_spice_level` integer 1–5, `max_spice_level` integer 1–5, and `limit` integer 1–100.

Output includes restaurant ID and open state, plus dishes with ID, name, veg type, Jain flag, spice level, allergens, price, prep minutes, rating, computed ETA, and `eligible_for_profile` with safe rejection reasons where applicable.

### `add_to_cart`

Adds or increments a dish in the authenticated user's active cart.

Input fields `dish_id` string required, `quantity` integer 1–20 required, and optional `max_total` integer rupees to set a request-specific cap.

The API checks ownership, restaurant opening, availability, diet, allergens, budget, and single-restaurant cart policy. It rejects an unsafe item without changing the cart and invalidates prior confirmations on success.

Output includes cart ID, revision, restaurant, items, subtotal, fees, total, ETA, and any safe validation notices.

### `view_cart`

Returns the authenticated user's active cart. It accepts an empty input object.

Output contains cart ID, revision, restaurant, item IDs and names, quantities, unit prices, subtotal, fees, total, ETA, and validation state.

### `preview_order`

Validates the current cart and creates a short-lived server-side confirmation record. It accepts an empty input object.

Output contains a random `confirmation_id`, expiry timestamp, cart revision, restaurant, items, delivery address summary, item subtotal, fees, total, and ETA. The ID is bound to the authenticated user, cart revision, total snapshot, and cart hash.

### `place_order`

Places an order after the user has agreed to the preview.

Input field `confirmation_id` string required.

The domain operation verifies ownership, expiry, unused state, current cart revision, price, availability, restaurant opening, and all safety constraints in the placement transaction. It consumes the ID as part of order creation. Reuse and replay are rejected.

Output contains public order ID, status, restaurant, total, ETA, and a tracking reference.

### `track_order`

Returns an order status for the authenticated owner.

Input field `order_id` string required. Output contains order ID, restaurant, item summary, current status, status timeline, total, and ETA. A different user's order is indistinguishable from a missing order.

### `cancel_order`

Attempts to cancel an order that is still in an eligible state.

Input field `order_id` string required. Output contains order ID, resulting status, and a user-safe reason if cancellation is no longer available.

## Error codes

| Code | Meaning |
|---|---|
| `UNAUTHENTICATED` | Missing, invalid, or expired bearer token |
| `NOT_FOUND` | Restaurant, dish, or owned order does not exist |
| `RESTRICTION_VIOLATION` | Diet or allergen rule failed |
| `BUDGET_EXCEEDED` | Current cart total exceeds the effective budget |
| `RESTAURANT_CLOSED` | Restaurant cannot accept orders |
| `ITEM_UNAVAILABLE` | Dish cannot currently be ordered |
| `CART_RESTAURANT_CONFLICT` | Cart already belongs to another restaurant |
| `CONFIRMATION_EXPIRED` | Confirmation ID expired |
| `CONFIRMATION_STALE` | Cart, prices, or availability changed after preview |
| `CONFIRMATION_USED` | Confirmation ID has already been consumed |
| `ORDER_NOT_CANCELLABLE` | Order is beyond the cancellation window |
| `VALIDATION_ERROR` | Input schema validation failed |

## Compatibility and acceptance checks

- Confirm all eight tools appear with typed schemas in MCP Inspector.
- Verify `POST /api/eval/token` returns a bearer token that can call the tools.
- Verify users cannot read or mutate one another's carts, confirmations, or orders.
- Verify preview IDs expire, cannot be replayed, and become stale after cart changes.
- Verify an order cannot be placed without a confirmation ID created for that user and cart.
