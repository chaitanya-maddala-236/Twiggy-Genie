# Swiggy and Zomato provider integration readiness

## Current state

Twiggy Genie currently runs against the supplied local restaurant/menu dataset and a local order simulator. `RestaurantProvider` defines restaurant search, menu retrieval, availability and delivery estimates. `OrderProvider` defines create, status and cancellation operations. `TwiggyLocalProvider` is the working default behind both REST and MCP surfaces. Its orders are returned with `provider_id: twiggy_local` and `fulfillment_mode: SIMULATED`, and the UI labels them as local simulated orders.

`SwiggyProvider` and `ZomatoProvider` are deliberately unconfigured commerce extension points. They fail closed with a partner-access error. No partner checkout endpoint or order state is fabricated. Separately, the profile UI has an optional direct Swiggy Food MCP read-only browse preview for addresses, restaurant discovery and menus. That feature is disabled by default, stores per-user PKCE credentials encrypted, and does not modify Twiggy's local cart or forward Swiggy results to the LLM. It does not provide a real Swiggy order flow.

The remote browse surface is deliberately narrow. It allows only `get_addresses`, `search_restaurants`, `get_restaurant_menu`, and `search_menu`. Swiggy's menu schema can omit dietary labels and does not provide complete allergen guarantees, so Twiggy does not use remote menus to satisfy user safety constraints or build the local cart. The UI asks the user to verify dietary restrictions with Swiggy.

## Access constraints checked on 2026-12-21

- Swiggy documents a developer MCP staging setup using OAuth 2.1 with PKCE. Its production access flow asks for an application and integration details and is reviewed by Swiggy. Staging instructions are available in the [Swiggy Builders Club developer quickstart](https://mcp.swiggy.com/builders/docs/start/developer/), and production requirements are described in [Swiggy production access](https://mcp.swiggy.com/builders/access/).
- Zomato publishes an MCP manifest describing restaurant discovery, menus, cart, orders and tracking. The manifest says third-party applications are currently not allowed and describes access for personal testing in the [official Zomato MCP server manifest](https://github.com/Zomato/mcp-server-manifest).

No Swiggy production access approval, callback allowlisting, data-processing approval, or partner contract was supplied with this project. The development feature can be enabled by a local operator for real-account browse testing under the documented Swiggy development flow, but it has not been exercised against a user account in this project. Production configuration remains unavailable until its gates are approved. Do not scrape consumer apps, claim production integration, or send real orders using the simulator.

## Adapter plan once access is granted

1. Obtain the partner's authorized API/MCP contract and credentials. Do not scrape consumer applications or infer undocumented endpoints.
2. Implement each provider against the existing restaurant and order interfaces, adding documented partner-specific cart validation, quote, fee, checkout, cancellation and tracking methods as required. Keep provider identifiers and availability separate from local dataset identifiers.
3. For Swiggy, retain the current user-consented OAuth 2.1/PKCE flow and encrypted per-user token storage. Confirm production callback allowlisting and scope with Swiggy. Do not put provider secrets in browser code or `.env.example` defaults.
4. Refresh menu, availability and price data before presenting a final quote. Show provider, restaurant, item, substitutions, fees, ETA and expiry. Fail closed if a quote is stale, a dish is unavailable, or safety metadata is missing.
5. Place orders only after an explicit user confirmation against the current provider quote. Use provider idempotency/replay protections and persist audit events without logging credentials or unnecessary personal data.
6. Map provider status events into the existing order lifecycle while retaining the provider's original order ID, cancellation rules and support path.
7. Add provider sandbox contract tests, payment/checkout approval checks, security review, privacy retention controls, rate limits, observability and a staged rollout before production enablement.

## Product behavior until then

The local catalog contains 120 sample restaurants and 3,000 sample menu entries. Meal-aware recommendation covers common Indian dishes present in those menus. If a requested dish is absent from eligible open menus, Genie asks about alternatives and leaves the cart unchanged. Prices, ETAs, restaurant names, simulated order states and delivery progress are local demo data. Production provider-backed ordering remains disabled until authorized access, technical approval, credentials, data-processing review, and safety-compatible item metadata are provisioned. Swiggy browse preview can be enabled locally with server-side configuration and remains separate from the local simulated cart and order lifecycle.
