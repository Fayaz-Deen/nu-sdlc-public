# Resiliency

Last reviewed: 2026-12-10

- Every call across a network boundary must have a timeout shorter than its caller's own timeout; a call with no timeout must not ship.
- A retry must be limited in count, must back off with jitter, and must only repeat an operation that is safe to repeat (idempotent, or carrying an idempotency key).
- A dependency that is down must degrade the feature that needs it, not the whole product; the degraded behavior must be stated in the FRD's edge cases.
- A write that spans two systems must not rely on both succeeding together; it must use an outbox, a saga or a reconciling job, and the FRD must say which.
- A queue or batch consumer must survive a poison message: after a limited number of attempts the message moves to a dead-letter place a human can inspect.
- Recovery targets (how much data may be lost, how long recovery may take) come from the engagement's `business-context/` file; agents must not invent them. Where none is stated, it is an open decision.
