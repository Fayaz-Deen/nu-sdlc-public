# Release Strategy

Last reviewed: 2026-12-10

- Every release must have a rollback path that was written before the release, not after a failure.
- A change that cannot be rolled back by redeploying the previous version (a destructive migration, a data backfill, an external contract change) must be hard-gate and must state its forward fix.
- A risky change for users should ship dark behind a flag and be turned on separately from the deploy; the flag must have an owner and a removal story.
- A schema change must be expand-then-contract: the new shape ships and is used before the old shape is removed, in a later release.
- A shared API or event must not change incompatibly in one release; consumers must be moved first, or the old version kept alongside.
- A release must name the signal that decides it is healthy and how long it is watched (`observability.md`).
