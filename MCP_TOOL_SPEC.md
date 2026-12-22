# MCP Tool Specification

The remote MCP server uses Streamable HTTP at `/mcp`. Every request requires `Authorization: Bearer <token>`. The server derives the user from the token. Tool arguments never accept a user ID.

The Genie backend uses the official MCP Python client against the same mounted Streamable HTTP app via an in-process ASGI transport. It forwards the authenticated user's bearer token. This exercises the protocol route, authentication middleware and registered tool schemas without a serverless network self-call.

## Shared types

- `restaurant_id` and `dish_id` are preserved dataset identifiers such as `R001` and `D0001`.
- `order_id` is a public ID such as `TG-ABC12345`.
- `diet` is `veg`, `eggetarian`, `nonveg` or `jain` in profile data.
- Currency values are integer rupees. Cart fees are zero.
- All tools return JSON objects. Error results use MCP `isError=true` and a text message beginning with the stable commerce error code.

## `search_restaurants`

Input fields

| Name | Type | Required | Constraint |
| --- | --- | --- | --- |
| `city` | string or null | no | Up to 80 characters. Defaults to the authenticated user's city |
| `cuisine` | string or null | no | Up to 100 characters |
| `min_rating` | number or null | no | 0 through 5 |
| `max_eta_minutes` | integer or null | no | 1 through 300 |
| `max_total` | integer or null | no | 1 through 100000 |
| `open_now` | boolean | no | Defaults true |
| `limit` | integer | no | 1 through 50, defaults 20 |

Output fields are `restaurants[]`, `applied_constraints`, `next_cursor`, `provider_id` and `catalog_mode`. Restaurant items include ID, name, city, cuisine, rating, current `is_open`, availability source, ETA, ETA location source and price band. `next_cursor` is currently null because pagination is not implemented.

Errors include `PROFILE_NOT_FOUND` and validation errors. The operation is read-only.

## `get_menu`

Input fields are required `restaurant_id` string of 1 to 12 characters, optional `query` up to 120 characters, optional `max_price` from 1 to 100000, optional `min_spice_level` and `max_spice_level` from 0 through 5, and optional `limit` from 1 through 100.

Output contains `restaurant` and `dishes[]`, plus provider metadata. Each dish includes ID, name, `veg_type`, `jain_friendly`, spice level, allergen list or null, price, prep minutes, rating, ETA, ETA source, profile eligibility and rejection reasons.

Errors include `NOT_FOUND`. Menu reading is read-only and can return a closed restaurant's catalog with `is_open=false`.

## `add_to_cart`

Input fields are required `dish_id` string, required `quantity` integer from 0 through 20, optional `max_total` integer from 1 through 100000, and optional `operation` enum `add` or `set` which defaults to `add`. Add requires quantity 1 through 20 and increments the existing quantity. Set means exact desired quantity and quantity 0 removes the dish. The profile budget is the ceiling. `max_total` can only tighten it.

Output is the updated cart object. Errors include `NOT_FOUND`, `RESTAURANT_CLOSED`, `RESTRICTION_VIOLATION`, `BUDGET_EXCEEDED`, `CART_RESTAURANT_CONFLICT` and `CART_STALE`. This is a mutation. Repeating an `add` call adds the quantity again, so it is not idempotent. A `set` call is repeatable when the requested quantity is unchanged.

## `view_cart`

Input has no fields. Output is the current owned cart with `cart_id`, `revision`, restaurant, item lines, subtotal, fees, total, budget, ETA and `is_valid`. This is read-only and creates an empty active cart if the user has none.

## `preview_order`

Input is `high_value_approved` boolean, default false. Output includes `confirmation_id`, `expires_at`, `cart_revision`, restaurant, items, delivery address, subtotal, fees, total, ETA, ETA source, `fulfillment_mode=SIMULATED`, `payment_mode=NOT_CHARGED` and `requires_high_value_confirmation`.

Errors include `CART_EMPTY`, `RESTAURANT_CLOSED`, `RESTRICTION_VIOLATION`, `BUDGET_EXCEEDED`, `PRICE_CHANGED` and `HIGH_VALUE_APPROVAL_REQUIRED`. Preview creates a new user-bound, expiring confirmation and does not place an order.

## `place_order`

Input is required `confirmation_id` string of 20 to 200 characters. Output is an owned order with ID, `PLACED` status, restaurant, total, ETA, address, items, initial timeline, provider and `fulfillment_mode=SIMULATED`.

Errors include `CONFIRMATION_INVALID`, `CONFIRMATION_USED`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_STALE`, `RESTAURANT_CLOSED`, `PRICE_CHANGED`, `RESTRICTION_VIOLATION` and `ORDER_RETRY_REQUIRED`.

Placement consumes the confirmation and creates the order in one transaction. A retry with the same confirmation and same owner returns the existing order. A different user cannot use it.

## `track_order`

Input is required `order_id` string. Output is the owned order and lifecycle timeline with simulated fulfillment label. It advances the local simulator before reading. Errors include `NOT_FOUND`.

## `cancel_order`

Input is required `order_id` string. Output is the owned order in `CANCELLED` with timeline and simulated fulfillment label. Only `PLACED` and `ACCEPTED` can be cancelled. Errors include `NOT_FOUND` and `ORDER_NOT_CANCELLABLE`. A repeated cancellation after the first is rejected because `CANCELLED` is terminal.

## Authentication and client verification

Create a test token with `POST /api/eval/token` and the exact profile body in `README.md`. Use `python scripts/mcp_smoke.py` with `MCP_SERVER_URL=https://<deployment>/mcp` to verify the real remote transport and all eight tools. `scripts/mcp_smoke.py` creates and cancels a simulated order.
