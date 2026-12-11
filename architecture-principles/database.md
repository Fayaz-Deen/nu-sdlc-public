# Database

Last reviewed: 2026-12-10

- Schema changes must go through versioned, ordered migrations kept in the repository; a manual change to a shared database must not happen.
- A migration must say whether it can be reversed; one that drops or rewrites data must be hard-gate and must state the backup taken before it runs.
- A migration on a large table must not lock it for longer than the engagement's stated tolerance; where none is stated, it must run online or in batches.
- Every query a user request can trigger must use an index or be bounded by a limit; an unbounded scan must not ship.
- A service must own its tables; another service reads them only through an API or a published event (`data-and-integration.md`).
- Constraints that protect correctness (not null, unique, foreign key) must live in the database, not only in code.
