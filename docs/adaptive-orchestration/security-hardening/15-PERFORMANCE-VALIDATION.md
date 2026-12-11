# 15 — Performance validation (F-7)

`nu-sdlc status` runs at every session start (SessionStart hook, 20 s limit).

## Method

`bench_status.py` (session scratchpad): `cli.main(["status"])` in-process, median of 5 runs, the number
of times the ledger file was parsed (`memory._parse`; before the change, calls of `read_events`), and
the peak traced memory. CPython 3.13.12, Apple silicon, no other load. Repositories: the reviewer's
synthetic one (20 stories, 20 000 events) and a small one (1 story, 20 events).

## Results

| Repository | Before (`main`, `dad517a`) | After (`fix/supervised-readiness`) |
|---|---|---|
| 20 stories, 20 000 events | 2.02 s, 12 ledger reads | 0.39 s, 1 parse |
| 1 story, 20 events | 0.42 s, 21 reads | 0.46 s, 1 parse (difference is noise) |
| Peak memory, 20 000 events | not measured before | about 20 MB (the parsed events, released at the end of the command) |

`trust_lines` alone, outside a command, still parses on each call (3 at 20 000 events, 0.46–0.53 s):
it is only called from `status` and `release state`, which both run inside the one-read scope.

## Integrity

The parse is the same loop as before (`memory._parse`): blank, non-JSON and malformed lines are
skipped as they were. The scope is a context variable set by `memory.one_read()` for one block: no
module-level cache, nothing across processes; a `log_event` inside the block drops the copy; each
caller gets copies of the events. Tests: `test_ledger_chain.py`
(`test_one_read_parses_once_filters_and_hands_out_copies`,
`test_a_write_inside_one_read_is_seen_and_outside_nothing_is_kept`,
`test_status_prints_the_same_with_one_read`).
