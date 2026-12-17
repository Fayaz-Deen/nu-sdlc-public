# Readiness decisions, 2026-12-16

Decisions the level-5 instrumentation needed, made from the code and the matrix text, with the reason and
how to reverse each. None changes a threshold, a hard blocker or the score.

## D-C1: a pull request's "changes requested" is an `implementation` failure

**Question.** `nu-sdlc pr sync` routed a changes-requested review back to Stage 10 with no category, so
C1 (`Failure classification picks the recovery strategy; bounded retries; exhaustion blocks and asks a
human`) read every one as `route verdict failed why=unclassified`.

**Options.** (a) Classify it. (b) Leave pull-request send-backs out of C1.

**Decision: (a), `category=implementation`** (nu_sdlc/pr.py, `sync`).
- A send-back is a real failure of the story's implementation found by a reviewer. Leaving it out would
  hide an unclassified route in C1's own subject instead of fixing it.
- `implementation` is the registry's category for "the code is wrong" (`loop.FAILURE_STRATEGY`: retry).
- Effect: retries stay bounded as before (the bound does not depend on the category). The only behaviour
  change is that a second send-back in a row reassesses instead of retrying blindly, which is the rule
  C1's own test holds (`test_recovery_strategy.py::test_same_category_twice_changes_strategy`).
- Tests: `test_pr.py::test_pr_sync_sends_requested_changes_back_to_stage_10` (the route verdict is `ok`
  with `category=implementation`) and `::test_one_review_sends_the_story_back_one_time` (the second
  review reassesses).
- Reversal: drop `category="implementation"` in `pr.sync`; C1 then counts send-backs as failures again.

## D-R5: R5 shares R4's `acceptance check` event

**Question.** R5 (`AC prose change (Verify line unchanged) goes to a human`) is measured by `acs_same=`
on R4's `acceptance check` note. The anti-cherry-picking rule refuses two criteria sharing opportunity
ids unless each declares the other in `shares_evidence_with`.

**Options.** (a) Share the event, declared on both contracts. (b) A separate R5 verdict event.

**Decision: (a).**
- R4 and R5 are one control: the acceptance contract frozen at branch start and after each run. R4 is the
  Verify-line half, R5 the prose half; the same comparison in `verify._log_acceptance` decides both.
- A second event would record the same comparison twice and add a write to every verify run.
- Failures are not counted twice: R4 fails on a mismatch between recorded checks, R5 only on
  `acs_same=none` (nothing to compare the criteria with).
- The sharing is declared, not hidden: `shares_evidence_with` is `["R5"]` on R4 and `["R4"]` on R5, and
  `test_level5_contracts.py` requires each contract's overlaps to equal exactly what it declares.
- Reversal: a `acceptance prose same|changed|none` verdict written beside R4's note, with R5's selectors
  moved to it and both `shares_evidence_with` emptied.
