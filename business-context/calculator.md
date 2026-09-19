# Calculator App

Last reviewed: 2026-09-19

Calculator App is a standalone, single-tenant web app — not a client engagement, not Faylo Pulse, not a food-business-ops item. Static frontend only: no backend, no auth, no persisted data, no PII.

## Modules

- **Calculator UI** — single page, keypad + display, basic arithmetic (add, subtract, multiply, divide). No history, no accounts.

## Business Rules

- No user data is collected or stored; nothing to retain, nothing to delete on request.
- No backend service and no external API calls — all computation is client-side.
- Division by zero and overflow must show an error state on the display, never a crash or silent wrong value.
- None of the existing `architecture-principles/*.md` files apply (they target commerce/backend/data-integration engagements); this product has no architecture-principles citation until it grows a backend or data layer.
