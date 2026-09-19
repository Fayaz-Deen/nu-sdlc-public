# Stage 05 — Architecture

Invoke `faylo-architect` against the FRD and `architecture-principles/*.md`. It assigns an autonomy tier and flags the blast radius. If the provisional read is async-review/hard-gate, or the FRD touches auth, payments, PII, or a shared contract, `faylo-architect` invokes `faylo-security-architect` for a threat-model pass before finalizing the tier. Proceed automatically to Stage 06 once a tier is assigned — tier assignment can only tighten downstream, never loosen.
