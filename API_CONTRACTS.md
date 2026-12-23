# REST API Contracts

All commerce and account routes require a bearer token unless the route is signup, login, health or the evaluation-token helper. Browser requests may use the HttpOnly `tg_session` cookie. Errors from commerce routes use `{"error":{"code":"...","message":"..."}}`.

## Authentication

| Method and path | Request | Success |
| --- | --- | --- |
| `POST /api/eval/token` | `diet` enum, `allergens` string array, `city` string, `budget` integer | `{"token":"opaque bearer token"}` |
| `POST /api/auth/signup` | `display_name`, `email`, `password`, `city`, optional `address`, `diet`, `allergens`, `budget`, paired `latitude` and `longitude` | `expires_at`, `user` profile |
| `POST /api/auth/login` | `email`, `password` | `expires_at`, `user` profile and HttpOnly session cookie |
| `POST /api/auth/logout` | Empty body | `{"success":true}` |
| `GET /api/profile` | None | Profile fields including city, diet, allergens, budget, address and coordinates |
| `PATCH /api/profile` | Any subset of profile fields | Updated profile |

The evaluator accepts the exact required request shape. Its city must match one of the six seeded cities. It does not require address or coordinates.

## Commerce

| Method and path | Request or query | Success |
| --- | --- | --- |
| `GET /api/restaurants` | Optional `city`, `cuisine`, `min_rating`, `max_eta_minutes`, `max_total`, `limit` | `restaurants`, `applied_constraints`, `next_cursor`, `provider_id`, `catalog_mode` |
| `GET /api/restaurants/{restaurant_id}/menu` | Optional `query`, `max_price`, `limit` | `restaurant`, `dishes`, provider metadata |
| `GET /api/cart` | None | Cart ID, revision, restaurant, item lines, subtotal, zero fees, total, budget and ETA |
| `POST /api/cart/items` | `{"dish_id":"D0001","quantity":1,"max_total":500}` where `max_total` is optional | Updated cart |
| `DELETE /api/cart/items/{dish_id}` | None | Updated cart |
| `PATCH /api/cart/items/{dish_id}` | `{"quantity":0}` through 20 | Updated cart |
| `DELETE /api/cart` | None | Empty updated cart |
| `POST /api/orders/preview` | Optional `{"high_value_approved":false}` | Confirmation ID, expiry, revision, items, address, total, ETA, simulation labels |
| `POST /api/orders` | `{"confirmation_id":"..."}` | Order ID, status, restaurant, items, total and simulated fulfillment labels |
| `GET /api/orders/{order_id}` | None | Owned order and lifecycle timeline |
| `POST /api/orders/{order_id}/cancel` | None | Updated order or cancellation error |
| `GET /api/orders` | None | Up to 50 owned orders |
| `GET /api/events/orders` | None | Authenticated SSE order status stream |

The preview response uses `fulfillment_mode=SIMULATED` and `payment_mode=NOT_CHARGED`. No payment or partner order is made.

## Optional Swiggy browse preview

The Swiggy routes require an authenticated Twiggy session and are disabled by default. If locally enabled, they use the current user's Swiggy OAuth token only. `POST /api/swiggy/connect` starts dynamic-client OAuth 2.1 PKCE and returns an authorization URL. `GET /api/swiggy/callback` consumes the short-lived single-use state and stores encrypted per-user tokens. `POST /api/swiggy/disconnect` revokes that Swiggy session when reachable and deletes local tokens.

`GET /api/swiggy/addresses?page=1` returns the user's saved addresses. `POST /api/swiggy/restaurants/search` accepts `address_id`, `query`, and an optional `offset`. `POST /api/swiggy/menu` accepts `address_id`, `restaurant_id`, and optional category page parameters. `POST /api/swiggy/menu/search` accepts `address_id`, `query`, optional `restaurant_id`, `veg_only`, and offset. The backend only forwards these to the read-only Swiggy Food MCP allowlist. It has no Swiggy cart, payment, or order placement route.

Production additionally requires explicit server configuration for Swiggy access approval, exact callback allowlisting, and data-processing approval. A local preview does not mean production access or an external order is available.

## Other application routes

`POST /api/chat` accepts `message`, optional `session_id` and optional `language` (`en` or `hinglish`) and responds as an SSE stream with `trace`, `token` and `done` events.

Group routes are `POST /api/groups`, `POST /api/groups/{share_code}/join`, `GET /api/groups/{share_code}`, `POST /api/groups/{share_code}/items`, `DELETE /api/groups/{share_code}/items/{dish_id}` and `POST /api/groups/{share_code}/checkout`.

`GET /health` is process liveness. `GET /ready` checks database access.

## Standard error envelope

| Status | Meaning | Examples |
| --- | --- | --- |
| 400 | Invalid business operation | `CART_EMPTY`, `RESTRICTION_VIOLATION`, `ORDER_NOT_CANCELLABLE` |
| 401 | Missing, invalid or expired session | HTTP authentication response |
| 403 | Authenticated user lacks ownership or group membership | `GROUP_MEMBERSHIP_REQUIRED` |
| 404 | Owned or requested resource not found | `NOT_FOUND`, `PROFILE_NOT_FOUND` |
| 409 | Resource or confirmation changed | `CONFIRMATION_STALE`, `PRICE_CHANGED`, `HIGH_VALUE_APPROVAL_REQUIRED` |
| 422 | Schema or coordinate validation failure | FastAPI validation response |
| 503 | Provider, database or retry failure | `PARTNER_PROVIDER_NOT_CONFIGURED`, `ORDER_RETRY_REQUIRED` |

The current app does not promise a versioned public REST API or stable rate limits. FastAPI's OpenAPI document reflects the runtime route schemas.
