# State Machines

## Cart

```text
No active cart --view_cart/add_to_cart--> ACTIVE revision 0 or higher
ACTIVE --add/remove/quantity/clear--> ACTIVE with revision increment
ACTIVE --successful place_order--> ORDERED
```

Only one restaurant may be in a cart. A mutation invalidates confirmations by changing the revision. A cart is user-owned.

## Preview confirmation

```text
NONE --preview_order--> VALID
VALID --expiry--> EXPIRED
VALID --cart/profile/catalog/availability change--> STALE
VALID --successful placement--> CONSUMED
CONSUMED --retry by same user--> existing order result
```

The stored record is bound to user, cart, revision, cart contents, current catalog data, profile restrictions, address and coordinates. Default TTL is five minutes.

## Order simulator

```text
PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
PLACED -> CANCELLED
ACCEPTED -> CANCELLED
```

The transitions are timed local simulation. They do not mean a partner restaurant accepted, payment completed or a courier is physically delivering. Cancellation is rejected after preparation starts.

## Genie consent flow

```text
User request -> candidate and restriction checks -> cart mutation -> preview -> explicit yes -> place_order
                                                        \-> total > ₹2,000 -> extra preview approval -> preview
```

Approval to create a high-value preview and consent to place an order are separate user decisions. An ambiguous response such as “looks good” does not place an order. The browser uses the returned preview before it enables placement.
