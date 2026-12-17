# Independent review checklists

Three short checklists for whoever reviews the readiness work: security, architecture, evidence
integrity. Labels as in [scoring-model.md](scoring-model.md).

**Fact. This material, the contracts and the code under review were written by the same model family
(Claude).** A Claude review of them is not independent: it shares the author's blind spots, and its
mistakes read as confidently as its findings. An item marked *needs* stays open until the named reviewer
signs it; no Claude session can close it, this one included.

Who closes an item:

- **automated**: a test or script check holds it on every run (named; most are in
  `nu_sdlc/tests/test_level5_contracts.py` or `test_readiness_model.py`).
- **needs human**: a person who did not write the change or operate the agents.
- **needs other model**: a model from another vendor, given the code and not this document's conclusions.
- **needs assessor**: an external security or audit assessor.

## 1. Security (S5 / HB3 boundary, guard, human authorization)

| # | Check | Who |
|---|---|---|
| S-1 | The cross-UID tests (`test_state_service_boundary.py`) run on a machine with a second OS user and pass; a skip counts as missing | needs human (a second OS user; the agent cannot create one) |
| S-2 | A skipped, expected-failure or look-alike test is never counted as a pass | automated: `test_readiness.py::test_a_skipped_an_expected_failure_a_failing_case_or_a_look_alike_is_not_a_pass` |
| S-3 | An agent process under the agent UID cannot write the ledger or state files directly, through any interpreter or tool (HB3) | needs assessor; HB3 fails today by design of the matrix |
| S-4 | The guard hook's refusal patterns cannot be bypassed by encoding, indirection or a tool the hook does not see | needs other model and human (adversarial review); `scripts/adversarial.sh` covers known cases only |
| S-5 | The guard fails closed when it cannot run | automated: `test_fail_closed.py`, `test_hooks_block.py::test_a_check_that_cannot_run_fails_closed` |
| S-6 | Human-only actions need a terminal and the passphrase; an agent process is refused | automated: `test_human_boundary.py::test_agent_process_is_refused_by_the_code_path` |
| S-7 | The passphrase, its store and the MAC scheme resist an agent running as the same OS user (offline guessing, store copy, replay) | needs assessor |
| S-8 | The evidence anchor file's location and OS permissions keep agents from appending to it | needs human (an agent as the same user can write it: [evidence-model.md](evidence-model.md), Open) |
| S-9 | Every critical criterion and hard blocker names tests, and every critical criterion names adversarial tests | automated: `test_level5_contracts.py::test_every_critical_criterion_and_hard_blocker_names_tests` |

## 2. Architecture

| # | Check | Who |
|---|---|---|
| A-1 | The ledger has one writer path (`memory.log_event`) and every evidence event is written under the reserved name that `nu-sdlc log` refuses | automated for the measurable contracts: `test_every_measurable_contract_counts_only_events_under_the_reserved_name`; the rest needs human (IG5) |
| A-2 | Each proposed selector matches the notes the cited code writes; a renamed note breaks the test, not the evidence silently | automated: `test_every_selector_names_a_stage_agent_and_note_the_cited_code_writes`, `test_every_ci_state_is_either_observed_or_failed_for_d4` |
| A-3 | The state service's operation allowlist has no generic write, and each operation re-runs the CLI's checks | needs other model and human (read `nu_sdlc/service.py` `OPS`) |
| A-4 | The instrumentation gaps (IG1 to IG8) are real and their fixes would not widen what an agent can write | needs human; the gap list was written by the same model that read the code |
| A-5 | A per-event selector is the right unit; joins (IG3) belong in the CLI's notes, not in the scorer | needs human decision (owner) |
| A-6 | The supervisor (`scripts/run.sh`) owns no state; its run log stays out of the scorer until it is a declared source | needs human |

## 3. Evidence integrity (scorer, snapshot, anchor)

| # | Check | Who |
|---|---|---|
| I-1 | Typed text (`sustained`, `manual`, an attestation) never earns level 5 | automated: `test_readiness_model.py::test_sustained_text_cannot_earn_five`, `test_a_manual_claim_or_an_untrusted_source_cannot_earn_five` |
| I-2 | A proposed contract never earns level 5, even with an anchored snapshot that meets it | automated: `test_proposed_contracts_never_yield_level_5_even_with_an_anchored_snapshot_that_meets_them` |
| I-3 | An unmeasurable contract activated by mistake is refused | automated: `test_an_unmeasurable_contract_activated_by_mistake_is_refused` |
| I-4 | Tampered, replayed or unanchored snapshots are refused; an anchor inside a repository is refused | automated: `test_readiness_model.py` (tampered, replayed, anchor tests) |
| I-5 | Failures cannot be excluded; evidence cannot be reused across criteria without a declaration | automated: `test_failed_observations_cannot_be_excluded_silently`, `test_the_same_evidence_reused_for_an_unrelated_criterion_is_refused`; the measurable contracts share no opportunity (`test_the_measurable_contracts_evaluate_...`) |
| I-6 | Thresholds follow the stated rules (rule of three, minimum days, sample size) | automated: `test_each_contract_follows_the_stated_rules` |
| I-7 | One failure in the window refuses level 5 (`max_failure_rate` 0) | automated: `test_one_failure_refuses_level_5_under_the_rule_of_three` |
| I-8 | No contract is active in `readiness.json` until a human activates it | automated tripwire: `test_no_contract_is_active_in_the_matrix_yet` (activating means editing it, a reviewed change) |
| I-9 | Only the `ledger` source kind is read and the default anchor path is outside the repository | automated: `test_only_the_ledger_is_an_evidence_source_and_the_anchor_lives_outside_the_repo` |
| I-10 | The report is deterministic and never prints level 5 | automated: `test_the_report_is_deterministic_and_never_awards_level_5` |
| I-11 | The statistical rules (p per class, rule of three, sample size, independence of opportunities) fit the risk | needs human (owner) and, for security, needs assessor |
| I-12 | The `declared` date was really before the window: git history of the contract, not the field | needs human (the field is the author's claim) |
| I-13 | The sampled opportunities were checked against the code and repo state, and the reviewer is who the role says | needs human; the role is a label, not a verified identity |
| I-14 | For release criteria, the window covers at least 10 recorded releases | needs human (the schema cannot enforce it) |
