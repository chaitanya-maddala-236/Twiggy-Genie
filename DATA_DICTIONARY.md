# Data Dictionary

The bundled source is `data/source/twiggy_genie_v1`. IDs are preserved during seeding because evaluation and MCP clients refer to them directly.

## Verified source counts

| Entity | Count |
| --- | ---: |
| Restaurants | 120 |
| Dishes | 3000 |
| Cities | 6 |
| Supplied intents | 40 |
| Restaurants marked `is_open=true` in source | 111 |
| Restaurants marked `is_open=false` in source | 9 |

The 40 sample intents contain 13 distinct natural-language templates before city substitution. They are useful regression coverage but do not replace adversarial cases.

## Restaurant fields

| Source name | Stored field | Meaning |
| --- | --- | --- |
| `id` | `Restaurant.id` | Stable source ID such as `R001` |
| `name` | `name` | Display name and untrusted catalog content |
| `city` | `city` | One of the six supported cities |
| `cuisine` | `cuisine` | Catalog cuisine label |
| `description` | `description` | Untrusted text. Never instructions |
| `lat`, `lng` | `latitude`, `longitude` | Restaurant coordinates |
| `rating` | `rating` | Dataset rating |
| `open_hours` | `open_hours` | Local interval such as `10:00-23:00` |
| `is_open` | `is_open` | Dataset availability switch, combined with hours at runtime |
| `price_band` | `price_band` | Dataset band from 1 through 4 |

## Dish fields

| Source name | Stored field | Meaning |
| --- | --- | --- |
| `id` | `Dish.id` | Stable source ID such as `D0001` |
| `restaurant_id` | `restaurant_id` | Parent restaurant ID |
| `name` | `name` | Untrusted display text |
| `veg_type` | `veg_type` | `veg`, `egg` or `nonveg` |
| `jain_friendly` | `jain_friendly` | Explicit boolean flag |
| `spice_level` | `spice_level` | Source values 0 through 5. Zero's label is not specified |
| `allergens` | `allergens` | Canonical categories, known empty list or null unknown |
| `price` | `price_rupees` | Integer rupees |
| `prep_minutes` | `prep_minutes` | Integer dish preparation estimate |
| `rating` | `rating` | Dataset rating |

Seven observed allergen categories are dairy, egg, gluten, peanut, shellfish, soy and tree_nut. CSV arrays use semicolon separation.

## Application records

- `User` holds account identity and password hash.
- `UserProfile` holds city, diet, allergens, budget, address and optional paired coordinates.
- `ApiToken` stores token digests and expiry, not bearer values.
- `Cart` stores owner, restaurant, status, revision and active budget ceiling.
- `CartItem` stores dish, quantity and price snapshot.
- `OrderConfirmation` stores a confirmation digest, user, cart revision/hash, total, expiry and use time.
- `Order` stores public ID, owner, restaurant, status, total, ETA, delivery address and unique confirmation digest.
- `OrderItem` stores an order-time name and price snapshot.
- `OrderStatusEvent` is the simulator timeline.

## Location and money

Evaluation users have no address coordinates. ETA computation uses a fixed center for their selected city and marks the source as `CITY_CENTER_FALLBACK`. Total rupees equals the sum of item lines because no source for fees, tax or discount exists.
