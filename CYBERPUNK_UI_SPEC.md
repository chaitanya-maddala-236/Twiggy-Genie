# Twiggy Genie cyberpunk UI specification

## 1. Design intent

Build a food-ordering interface with a dark, high-contrast cyberpunk visual language. It should feel technical and atmospheric while keeping the chat, food details, allergens, price, and order confirmation easy to understand.

The interface uses neon accents to indicate focus, progress, and action. Important safety information remains readable without relying on color or animation.

## 2. Visual system

### Color tokens

| Token | Hex | Use |
|---|---|---|
| `bg-void` | `#080B14` | Main canvas |
| `surface-1` | `#101624` | Sidebar and panel backgrounds |
| `surface-2` | `#151D2B` | Cards, inputs, tool rows |
| `border-cool` | `#253449` | Borders and separators |
| `text-primary` | `#E9F2FF` | Main text |
| `text-muted` | `#94A6BD` | Supporting text |
| `neon-cyan` | `#00D9F5` | Primary action, active selection, links |
| `neon-magenta` | `#FF3D9A` | Secondary highlight and assistant accent |
| `neon-violet` | `#9B7BFF` | Agent activity and selected navigation |
| `signal-amber` | `#FFD166` | Warnings, ETA and attention-needed states |
| `signal-green` | `#55E6A5` | Passed checks and completed order states |
| `signal-red` | `#FF5A70` | Blocking errors and rejected items |

Use `neon-cyan` and one secondary accent per view. Keep large surfaces dark. Reserve glow for focus rings, small status markers, and the main action. Food imagery can provide warm color and texture without changing the interface palette.

### Typography and shape

- Use Space Grotesk or a similar legible sans-serif for headings and body copy.
- Use IBM Plex Mono or a similar monospace face for tool names, order IDs, timestamps, and compact telemetry.
- Use clear, sentence-case labels. Avoid long passages in all caps.
- Use 10–14 px corner radii, thin borders, and restrained inner highlights.
- Use a subtle grid, scanline, or city-light texture only as decoration behind content. Keep it low contrast and disable it in reduced-motion mode.

## 3. Desktop layout

```text
┌─────────────────────┬────────────────────────────────────┬─────────────────────┐
│ Navigation          │ Genie conversation                  │ Live cart           │
│ 240 px              │ Flexible center column              │ 340 px              │
│                     │                                     │                     │
│ Logo / city         │ Header and connection state         │ Restaurant and ETA  │
│ New chat            │ Messages and recommendations        │ Items and quantity  │
│ Recent chats        │ Tool activity cards                 │ Subtotal and total  │
│ Orders / profile    │ Composer                            │ Preview action      │
└─────────────────────┴────────────────────────────────────┴─────────────────────┘
```

- Use a persistent left rail for navigation, recent conversations, order history, and profile.
- Make the center chat the dominant visual area with a readable content width.
- Keep the cart visible on wide screens and update it from backend state.
- Use a compact top bar for city, account, connection status, and cart revision or sync indicator where helpful.

## 4. Mobile layout

- Use a single chat column with a top menu and persistent message composer.
- Open navigation in a drawer.
- Open the cart in a bottom sheet with a clear total and a full-width preview button.
- Keep order confirmation as a focused screen or full-height sheet.
- Use touch targets of at least 44 px and avoid horizontal scrolling for essential content.

## 5. Screen behavior

### Welcome and authentication

- Lead with a concise invitation and a few example requests.
- Keep login and signup forms on dark surfaces with visible labels and error text.
- Show dietary preferences and allergen selections as readable chips with text labels.

### Chat and recommendations

- Distinguish user messages from Genie responses using alignment, border treatment, and labels as well as color.
- Show restaurant and dish recommendations in compact cards with name, price, rating, ETA, diet classification, Jain status, spice level, and allergen details.
- Mark tool activity as a collapsible timeline with actual public tool names and user-readable status. Example states are running, complete, and needs attention.
- Show the input as active during normal use and prevent accidental duplicate submissions while a request is being sent.

### Cart and preview

- Display item names, quantities, unit prices, subtotal, fees, total, restaurant, address summary, and ETA.
- Make diet and allergen status visible beside each selected item.
- Preview shows the complete order and a clear `Confirm order` action.
- A changed cart visibly invalidates the previous preview and requires a new one.
- For totals above ₹2,000, show a second explicit confirmation step with the total repeated.
- The confirmation action remains unavailable until a valid server-issued preview exists.

### Order tracking

- Show order ID, restaurant, total, ETA, and an accessible status timeline for Placed, Accepted, Preparing, Out for delivery, and Delivered.
- Include a text status alongside any icon or progress color.
- Keep cancellation available only while the API says the order is eligible.

## 6. Interaction and state design

Use the backend as the source of truth for cart, confirmation, order, and profile state. The browser may optimistically show loading feedback but must reconcile against the API or MCP result.

Important UI states include:

- Searching, tool call running, and response streaming
- Clarification required
- No matching restaurants or dishes
- Restaurant closed or item unavailable
- Diet or allergen restriction blocked
- Budget or ETA exceeded
- Cart changed and preview stale
- Confirmation expired or already used
- Order placed, updating, delivered, or not cancellable
- Network, auth, API, and MCP errors

Show error details in clear language and retain the conversation so users can recover. Tool traces display public operation status only. Never show hidden model reasoning, system prompts, bearer tokens, or raw internal errors.

## 7. Accessibility and motion

- Maintain strong text contrast against dark surfaces. Verify final token pairs with an automated contrast checker.
- Provide visible keyboard focus, semantic headings, labeled controls, and screen-reader announcements for streaming and order status changes.
- Pair color with text, icon shape, and accessible labels for diet, allergen, success, warning, and error states.
- Support reduced motion. Keep transitions short and functional, and do not animate safety warnings or order totals in a way that makes them harder to read.
- Use responsive text sizing and preserve zoom and reflow behavior.

## 8. Component inventory

- `AppShell`, `NavigationRail`, `MobileNavigationDrawer`, `CitySelector`, `AccountMenu`
- `ConversationHeader`, `MessageList`, `UserMessage`, `GenieMessage`, `MessageComposer`
- `ToolActivityTimeline`, `ToolActivityRow`, `StreamingIndicator`, `ClarificationPrompt`
- `RestaurantCard`, `DishCard`, `DietBadge`, `AllergenList`, `EtaLabel`, `PriceLabel`
- `LiveCartPanel`, `CartItem`, `QuantityControl`, `CartTotals`, `PreviewSummary`, `ConfirmOrderPanel`
- `OrderStatusTimeline`, `OrderHistoryCard`, `ProfilePreferencesForm`
- Shared `Button`, `TextField`, `Select`, `Badge`, `Toast`, `Skeleton`, `EmptyState`, and `ErrorPanel`

## 9. UI acceptance checks

- A user can understand what Genie is doing from the visible tool activity without seeing private reasoning.
- Food details and restrictions are readable on desktop and mobile.
- The cart and preview reflect backend state after every tool mutation.
- No placement control is enabled before a valid preview.
- A cart edit invalidates an earlier preview.
- A high-value order prompts for a second explicit confirmation.
- Keyboard and screen-reader users can complete search, cart review, and confirmation.
- Contrast and responsive layouts are verified in implementation tests.
