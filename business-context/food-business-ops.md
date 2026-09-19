# Food Business Operations

Last reviewed: 2026-09-18

Crispy Kitchen (halal fried chicken, Food Bazaar, Palanganatham) and Hotel Buhari/Arabian Grills, both in Madurai. Included here to show the SDLC framework is domain-agnostic: "delivery" doesn't have to mean software. Agents assisting with menu changes, vendor/process changes, or marketing campaigns for these businesses follow the same clarity-gate-then-tiered-autonomy pattern as a software change, with "code" replaced by "operating procedure or marketing asset."

## Business Rules

- A change to a public-facing menu item, price, or a legal/compliance matter (halal certification claims, food-safety labeling) is always hard-gated — never shipped without Faylo's explicit sign-off, regardless of how small it looks.
- Marketing copy and creative for either business must not make health, medical, or nutritional claims — a general risk-averse default for a small food business without a legal/regulatory review function.
- Any AI-assisted content (social captions, menu descriptions, promotional images) is drafted, not auto-published — the async-review tier is the default even when nothing above is triggered.
- Vendor and supply-chain process changes (e.g., a new supplier) are treated as low-risk/autonomous only if they don't touch pricing or the halal-certified supply chain; both businesses depend on maintaining halal certification continuity.
