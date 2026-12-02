# Performance Budgets

Last reviewed: 2026-12-02

- An API endpoint must answer within 500 ms at the 95th percentile under the engagement's expected load, measured at the service boundary.
- A page must meet the "good" Core Web Vitals limits at the 75th percentile: Largest Contentful Paint at or under 2.5 s, Interaction to Next Paint at or under 200 ms, Cumulative Layout Shift at or under 0.1.
- An engagement's `business-context/` file may set a tighter budget; it must not set a looser one without a decision record.
- A change above the autonomous tier must not ship with a measured result over budget.
- A surface with no measurement must be reported as not measured; it must not be reported as within budget.
