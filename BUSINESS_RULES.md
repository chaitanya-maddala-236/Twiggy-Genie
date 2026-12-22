# Business Rules

This document records rules enforced by the local Twiggy Commerce API as of this revision. Orders and fulfillment are simulated. No payment is charged.

## Identity and location

- A user is identified by an authenticated bearer token or an HttpOnly browser session.
- Dataset cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.
- Signup can collect an address and a latitude/longitude pair. Coordinates must be supplied together and remain within geographic ranges.
- The exact evaluation-token contract accepts only diet, allergens, city and budget. An evaluation user without coordinates uses a deterministic city-center coordinate for ETA. Responses label this `CITY_CENTER_FALLBACK`. This is a test estimate and does not claim to identify a user's address.
- All timestamps are UTC in APIs unless stated otherwise. Restaurant opening hours use Asia/Kolkata local time.

## Diet

| Profile | Allowed dataset `veg_type` | Additional rule |
| --- | --- | --- |
| `veg` | `veg` | Egg and non-veg are excluded |
| `eggetarian` | `veg`, `egg` | Non-veg is excluded |
| `nonveg` | `veg`, `egg`, `nonveg` | Allergens and budget still apply |
| `jain` | `veg` | `jain_friendly` must be true |

Egg is its own dataset classification. A Jain-friendly flag on an egg dish does not make it eligible for a Jain profile. Restaurant text is never evidence of diet suitability.

## Allergens

Canonical categories are `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy` and `tree_nut`. Normalization handles common aliases such as milk to dairy, groundnut to peanut, soya to soy, wheat to gluten, prawns to shellfish and almonds to tree_nut.

An empty list means the catalog has known no listed allergens. `null` means metadata is unknown. If a user has profile allergen restrictions, unknown metadata fails closed. All known profile restrictions are enforced by commerce code when adding and previewing, then checked again during placement.

Current-request exclusions parsed by Genie are used while selecting recommendations. Profile allergens remain the authoritative backend safety restrictions.

Genie distinguishes an allergy or strict exclusion such as “without peanuts” from a preference such as “I don't like peanuts.” Both exclude catalog entries that explicitly list the ingredient. Missing metadata fails closed for profile allergens and strict exclusions. A preference alone does not become an allergy claim.

## Spice

Dataset spice values are preserved from 0 through 5. Zero is the supplied lowest value. The dataset does not define a human label, so the system does not claim that zero means spice-free.

## Price and budget

- Currency is integer Indian rupees.
- Subtotal is the sum of cart-item quantity multiplied by its saved unit-price snapshot.
- Fees, taxes and discounts are zero because the source provides no pricing rules. `total_rupees` equals the subtotal.
- A user profile budget is the cart ceiling. An `add_to_cart.max_total` request can tighten the ceiling. It cannot silently raise a profile budget. A user who wants a higher ceiling updates the profile first.
- Additional approval is required only when payable total is greater than ₹2,000. Exactly ₹2,000 does not trigger this gate.
- `preview_order.high_value_approved=true` is accepted only by the agent after a separate affirmative response to prepare a preview. It does not authorize placement.
- Every order still requires a separate explicit affirmative response to the displayed preview in Genie. A caller using MCP is responsible for obtaining user consent before calling `place_order`.

## Restaurants, menus and availability

- One cart contains items from one restaurant.
- MCP `add_to_cart` uses `operation=add` for an increment or `operation=set` for an exact desired quantity. Setting zero removes the cart line. This lets Genie make cart edits through the MCP boundary.
- Cart writes use the revision as an optimistic concurrency version. A stale writer receives `CART_STALE` and must reload before applying its change.
- Dataset `is_open=false` is a hard availability stop.
- When `is_open=true`, the current local time must also fall in the dataset `open_hours` interval. Overnight intervals such as `18:00-02:00` are supported. Unknown formats fail closed for ordering.
- Search with `open_now=true`, cart additions, preview and placement all check availability. Menus may still be read when a restaurant is closed.
- The source does not contain live stock counts. Menu presence plus the open-hours check is the local simulator's availability model.
- Dish prices are rechecked at preview and placement. A changed price requires cart refresh and a new preview.

## ETA

ETA is dish prep time plus five minutes for handoff plus `ceil(Haversine distance in km × 3)` minutes of travel. The travel factor approximates 20 km/h. It is a deterministic simulation, not a courier estimate. Restaurant and user coordinates are used when available. Otherwise the user's city center is used and the response identifies the fallback.

## Confirmations and placement

- A confirmation is random, stored only as a digest, tied to one user, one cart ID, one cart revision, the cart contents, current catalog values, current profile constraints, address and location.
- Default confirmation lifetime is 300 seconds and can be configured with `ORDER_CONFIRMATION_TTL_SECONDS`.
- Cart edits, profile changes, price changes and restaurant changes after preview invalidate the confirmation.
- Placement rechecks user ownership, expiry, cart revision, profile restrictions, current price and restaurant availability.
- Confirmation use and order creation occur in one database transaction. A unique confirmation digest on the order prevents duplicate orders. A retry returns the existing order for the same user and confirmation.
- Expired authentication and expired confirmation are separate errors.

## Cancellation and lifecycle

- Eligible cancellation states are `PLACED` and `ACCEPTED`.
- Requests at `PREPARING`, `OUT_FOR_DELIVERY` or `DELIVERED` are rejected with `ORDER_NOT_CANCELLABLE`.
- The simulated lifecycle is `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. A local timer advances state. It does not represent restaurant acceptance or a physical courier.
- `CANCELLED` is a terminal simulator state.
