# Error Catalog

REST commerce errors use `{"error":{"code":"CODE","message":"Human-readable message"}}`. MCP tool errors surface the same code and message in an MCP error result. FastAPI request-schema failures use its standard 422 validation response.

| Code | Meaning | Caller recovery |
| --- | --- | --- |
| `UNAUTHENTICATED` | Missing, invalid or expired bearer token | Sign in or create a new evaluator token |
| `PROFILE_NOT_FOUND` | User profile missing | Do not continue ordering. Repair account data |
| `NOT_FOUND` | Requested restaurant, dish or owned order does not exist | Refresh catalog or order history |
| `VALIDATION_ERROR` | Quantity or numeric business constraint failed | Correct input |
| `RESTRICTION_VIOLATION` | Item conflicts with profile diet or allergens | Do not retry the same item. Find an eligible option |
| `ALLERGEN_INFO_UNKNOWN` | Agent cannot verify requested allergen safety from missing metadata | Ask for another item |
| `RESTAURANT_CLOSED` | Dataset flag or current hours disallow order | Search another open restaurant |
| `ITEM_UNAVAILABLE` | Dish not on requested restaurant menu | Refresh menu |
| `CART_EMPTY` | No item to preview | Add an eligible item |
| `CART_RESTAURANT_CONFLICT` | Cart already contains another restaurant | Ask before clearing or keep current restaurant |
| `CART_STALE` | Another writer changed the cart revision | Reload the cart and reapply the user's desired change |
| `BUDGET_EXCEEDED` | Cart or request exceeds active profile budget | Reduce quantity or update the profile ceiling |
| `PRICE_CHANGED` | Current menu price differs from cart snapshot | Refresh cart and create a new preview |
| `HIGH_VALUE_APPROVAL_REQUIRED` | Total is above ₹2,000 without the extra approval flag | Ask user to approve preparing the preview |
| `CONFIRMATION_INVALID` | Unknown confirmation or wrong user | Create an owned preview |
| `CONFIRMATION_EXPIRED` | Preview TTL elapsed | Create a fresh preview |
| `CONFIRMATION_STALE` | Cart, profile, delivery data or other bound state changed | Refresh and preview again |
| `CONFIRMATION_USED` | Confirmation used without a matching existing order | Do not reuse. Check order history |
| `ORDER_RETRY_REQUIRED` | Transaction failed and no committed order was found | Check order history before retrying |
| `ORDER_NOT_CANCELLABLE` | Order has advanced beyond allowed cancellation states | Continue tracking the simulated lifecycle |
| `PARTNER_PROVIDER_NOT_CONFIGURED` | Swiggy or Zomato adapter has no authorized integration | Switch to `twiggy_local` |
| `LLM_NOT_CONFIGURED` | Groq provider selected without a server-side key | Set server environment values or use local deterministic mode |
| `LLM_TIMEOUT` | Configured model exceeded timeout | Retry after checking provider status. No order success is implied |
| `LLM_PROVIDER_ERROR` | Configured provider failed | Retry or use local mode. No order success is implied |
| `RATE_LIMITED` | Route or identity exceeded its fixed-window request limit | Wait for the `Retry-After` seconds and retry |

Authentication token expiry and order-preview expiry are separate. A fresh login does not refresh an old order confirmation.
