# Stage 13 — Observe (continuous)

Runs after release, for the life of the engagement — not a single pass. `faylo-sre-engineer` defines/updates SLOs and runbooks; `faylo-secops-analyst` watches for live security incidents; `faylo-data-engineer` watches pipeline freshness and data-quality drift; `faylo-performance-engineer` watches for production performance regressions. Any of these can open a brand-new work item, fed straight back into Stage 01 with no inherited tier assumption — this is the pipeline's closed loop, not a dead end.
