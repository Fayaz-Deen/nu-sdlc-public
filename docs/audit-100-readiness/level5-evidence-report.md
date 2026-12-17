# Level-5 evidence report

Source: `scripts/evidence_report.py`, contracts in
[level5-contracts.proposed.json](level5-contracts.proposed.json), tests in
`nu_sdlc/tests/test_level5_contracts.py`. Labels as in [scoring-model.md](scoring-model.md).

**Fact. 40 of 48 criteria are measurable from the ledger today, and none has evidence yet.** The other 8
are `not measurable` with their gap. This repo's own ledger holds governance and approval records only, no
delivery work, so every window count is 0; no contract is active. The proposed windows start on 2027-01-01, after a human activates
a contract.

The report is a progress view, not a score. Its verdict is `insufficient evidence` until every threshold
holds, and then it says only that the thresholds hold. Level 5 is awarded only by
`scripts/readiness.py --evidence <snapshot>` with an active contract and an anchored snapshot.

## How to reproduce

```text
python3 scripts/evidence_report.py --repo . --end 2026-12-15          # this repo's ledger only
python3 scripts/evidence_report.py --end 2026-12-15                   # every registered project, plus the snapshot sha256
python3 scripts/evidence_report.py --contracts active --end <date>    # the contracts active in readiness.json
```

The same inputs and `--end` give the same bytes (checked by the test suite and by running it twice).
"Selector hits (all history)" counts matching events in the whole ledger, outside any window; it checks
that the selectors find real events and is never evidence.

## Output on this repo (2026-12-15)

```text
# Level-5 evidence report (end 2026-12-15, contracts: proposed)

Not a score: level 5 is awarded only by scripts/readiness.py --evidence with an anchored snapshot.

- repo integ-w6: 54 ledger lines
- 40 of 48 contracts measurable
```

(The repo name is the worktree's folder name; its ledger is this checkout's own.)

| Criterion | Class | Opportunities | Failures | Days covered / required | Min opportunities | Selector hits (all history) | Verdict |
|---|---|---|---|---|---|---|---|
| U1 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| U2 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| U3 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| U4 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| U5 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| R1 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| R2 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| R3 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| R4 | critical | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| R5 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| A1 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| A2 | security | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| A3 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| A4 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| E1 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| E2 | critical | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| E3 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| E4 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| E5 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| V1 | critical | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| V2 | critical | 0 | 0 | 0 / 60 | 150 | - | not measurable: every floor run now says whether the guard ran |
| V3 | critical | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| V4 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| V5 | security | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| S1 | critical | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| S2 | critical | 0 | 0 | 0 / 60 | 150 | - | not measurable: owner decision needed: the one failure, a guard that fails open, happens where it cannot record |
| S3 | critical | 0 | 0 | 0 / 60 | 150 | - | not measurable: owner decision needed: an event in the ledger cannot vouch for the ledger |
| S4 | security | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| S5 | security | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| S6 | security | 0 | 0 | 0 / 60 | 150 | 0 | insufficient evidence: window 0 of 60 days; 0 of 150 opportunities |
| S7 | critical | 0 | 0 | 0 / 60 | 150 | - | not measurable: the gate's policy verdict is now logged |
| C1 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| C2 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| C3 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| C4 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| M1 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| M2 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| M3 | process | 0 | 0 | 0 / 30 | 60 | - | not measurable: a report, not a control: nothing in it can fail |
| M4 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |
| M5 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| D1 | critical | 0 | 0 | 0 / 90 | 150 | 0 | insufficient evidence: window 0 of 90 days; 0 of 150 opportunities |
| D2 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| D3 | operations | 0 | 0 | 0 / 90 | 30 | 0 | insufficient evidence: window 0 of 90 days; 0 of 30 opportunities |
| D4 | process | 0 | 0 | 0 / 90 | 60 | 0 | insufficient evidence: window 0 of 90 days; 0 of 60 opportunities |
| O1 | process | 0 | 0 | 0 / 30 | 60 | - | not measurable: the dashboard reads state and writes nothing |
| O2 | process | 0 | 0 | 0 / 30 | 60 | - | not measurable: a plain `gate` run logs nothing, and a missed invariant leaves nothing |
| O3 | process | 0 | 0 | 0 / 30 | 60 | - | not measurable: not a runtime control |
| O4 | process | 0 | 0 | 0 / 30 | 60 | 0 | insufficient evidence: window 0 of 30 days; 0 of 60 opportunities |

Each criterion's full gap is in the contracts file (`gap`, `events_today`). The cross-cutting
instrumentation gaps are listed in [evidence-model.md](evidence-model.md#instrumentation-gaps).

**Assumption.** The main checkout's ledger was not read: this run stayed in its worktree. Running the
first command in a checkout with a delivery ledger shows real selector hits.
