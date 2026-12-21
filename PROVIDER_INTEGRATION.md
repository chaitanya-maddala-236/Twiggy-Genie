# Swiggy and Zomato provider integration readiness

## Current state

Twiggy Genie currently runs against the supplied local restaurant/menu dataset and a local order simulator. It does not read live menus, validate live prices, submit transactions to Swiggy or Zomato, or track provider orders. The local demo must not be presented as a real provider order.

## Access constraints checked on 2026-12-21

- Swiggy documents a developer MCP staging setup using OAuth 2.1 with PKCE. Its production access flow asks for an application and integration details and is reviewed by Swiggy. Staging instructions are available in the [Swiggy Builders Club developer quickstart](https://mcp.swiggy.com/builders/docs/start/developer/), and production requirements are described in [Swiggy production access](https://mcp.swiggy.com/builders/access/).
- Zomato publishes an MCP manifest describing restaurant discovery, menus, cart, orders and tracking. The manifest says third-party applications are currently not allowed and describes access for personal testing in the [official Zomato MCP server manifest](https://github.com/Zomato/mcp-server-manifest).

No provider client ID, OAuth credentials, approved production account, or partner contract was supplied with this project. There is no provider access available to exercise. Do not scrape consumer apps, claim a live integration, or send real orders using the simulator.

## Adapter plan once access is granted

1. Add a provider adapter interface for restaurant discovery, menu refresh, cart validation, quote/fees, checkout, cancellation and order tracking. Keep the current local adapter as the deterministic demo implementation.
2. Implement a separate adapter for each provider using its approved MCP/API contract. Keep provider identifiers and availability separate from local dataset identifiers.
3. Implement OAuth 2.1/PKCE, encrypted token storage, refresh, revocation and clear user consent for each provider. Do not put provider secrets in browser code or `.env.example` defaults.
4. Refresh menu, availability and price data before presenting a final quote. Show provider, restaurant, item, substitutions, fees, ETA and expiry. Fail closed if a quote is stale, a dish is unavailable, or safety metadata is missing.
5. Place orders only after an explicit user confirmation against the current provider quote. Use provider idempotency/replay protections and persist audit events without logging credentials or unnecessary personal data.
6. Map provider status events into the existing order lifecycle while retaining the provider's original order ID, cancellation rules and support path.
7. Add provider sandbox contract tests, payment/checkout approval checks, security review, privacy retention controls, rate limits, observability and a staged rollout before production enablement.

## Product behavior until then

The local catalog contains 120 sample restaurants and 3,000 sample menu entries. Meal-aware recommendation covers common Indian dishes present in those menus. If a requested dish is absent from eligible open menus, Genie asks about alternatives and leaves the cart unchanged. Prices, fees, ETAs, restaurant names, simulated order states and delivery progress are demo data. Provider-backed ordering remains disabled until access and credentials are provisioned.
