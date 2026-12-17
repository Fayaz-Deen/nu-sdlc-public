# Readiness model review, 2026-12-11

An adversarial review of the readiness qualification model at `main` `1b1db88` (matrix 1.5.0, qualification
1.0.0 `approved`). Tests: `nu_sdlc/tests/test_readiness_adversarial_review.py`.

**Who reviewed.** An AI agent of the same model family that wrote the scorer, the matrix and most tests,
running as the owner's OS user. Nothing here is independent verification (section 4 says why that counts
as nothing for critical evidence). No governed file was changed; the digest is still
`82c4536e…d532`.

**Labels.** **Fact** cites a `file:line`, a command or a test. **Assumption** is a choice a reviewer may
reject. **Open** is unanswered. A test marked `xfail(strict=True)` asserts the secure property and fails
today on purpose: it documents an open hole.

## 0. Findings against the eight challenges

| # | Challenge | Result | Evidence |
|---|---|---|---|
| 1a | Edit `readiness.json` (states, tests, blockers, thresholds, `status`, n/a, dimensions) | **Closed** for qualification while the anchor file is trustworthy | Fact: governed fields `readiness_v2.py:21,49-51`; tests `test_every_governed_edit_changes_the_digest`, `test_the_qualification_status_text_and_an_na_critical_are_governed`, `test_a_renamed_named_test_counts_missing_and_changes_the_digest` |
| 1b | A repo-root `conftest.py`, `nu_sdlc/conftest.py`, `pytest.ini` or `[tool.pytest.ini_options]` | **Open, critical** | Fact: `_test_files` hashes only `nu_sdlc/tests/**` and the three scripts (`readiness_v2.py:32-36`); pytest's rootdir is the repo root with `configfile: pyproject.toml` (observed, `pytest --co`). A root conftest flipped a failing hard-blocker test to `passed` with the digest unchanged: `test_a_root_conftest_that_rewrites_outcomes_voids_the_approval`, `test_pytest_configuration_outside_the_test_folder_is_governed[4 cases]` |
| 1c | Duplicate criterion id | **Open, high** | Fact: `level = {r["id"]: …}` keeps the last row (`readiness_v2.py:127`); `test_a_duplicate_criterion_id_cannot_satisfy_a_critical_gate`. The digest changes, so the owner would have to approve it unseen |
| 1d | Fields outside the digest (`reviewer`, `capability`, `provenance`, `limitations`, `verification_method`, `version`, `note`) | **Open, medium**: no gate reads them, the report prints them | Fact: `readiness_v2.py:21,116-120`; `test_a_typed_reviewer_claim_is_governed` |
| 1e | Product code a named test only mocks | **Open, high** (see 4) | Fact: `nu_sdlc/*.py` is outside the digest by design; `test_hb1_named_test_kills_a_mutant_without_the_passphrase_check` |
| 1f | The headline score | **Open by design** | Fact: neither v1 nor v2 score reads governance (`readiness.py:127-152`; scoring-model.md "The score itself is not gated") |
| 2 | Forge a ledger event | **Same UID: open. Cross UID: closed only in a test harness** | Fact: `test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain` passes (forgery accepted). HB3's cross-UID test runs only with `NU_SDLC_TEST_AGENT_USER`; without it, it counts missing (`test_the_cross_uid_hb3_test_counts_missing_without_a_second_os_user`). Fact (observed): no state service runs on this machine, `~/nu-sdlc/nu-sdlc/` is owned by uid 504 (the owner), and this agent session runs as uid 504. HB3 holding proves the mechanism on this Mac, not that the operating deployment uses it |
| 3 | One OS identity impersonates another agent | **Open (stated residual)** | Fact: `session.open` takes only `runtime, story, stage` (`service.py:650`); `stage.log` takes `agent` as an argument (`service.py:152`); one session logged as `nu-developer` and `nu-code-reviewer`: `test_one_session_cannot_log_as_two_different_agents`. threat-model.md:48 states it |
| 4 | Passing test hides a missing capability | **Open** | Fact: HB1's first named test sets `CLAUDECODE=1` (`test_human_boundary.py:28-29`), which `human.py:255` calls "an early, friendly refusal"; a mutant with no passphrase check still passes it. The Touch ID path is named by no criterion (`test_the_touch_id_path_is_measured_by_some_criterion`). The autouse fixture stubs V2, V5, S4, S7 and the enrollment gate in every test without a marker (`conftest.py:34-60`) |
| 5 | Stale evidence | **Mixed** | D4 older head: closed (`pr.py:290`; named test `test_a_ci_pass_on_one_head_is_never_used_after_a_force_push`). D3 age: closed by `deploy.py:208-215` and `test_stale_evidence_is_not_verified`; the cap is human-set with no upper bound (`profile.py:404-410`). Level-5 snapshot: **open**, a snapshot can cut a ledger before in-window failures (`evidence_snapshot.py:121-130,210`; `test_a_snapshot_cannot_cut_failures_out_of_its_own_window`). Governance: **open**, every digest ever approved stays approved (`readiness_v2.py:82-88`; `test_a_superseded_governance_approval_does_not_come_back`); the live anchor file holds 5 approved digests |
| 6 | One observation earns level 5 | **Open in the evaluator**, closed only by contract values | Fact: the only floor is `max(1, min_opportunities)` (`evidence_snapshot.py:173`); `min_period_days`, `sample_size`, `max_evidence_age_days` come from the contract (`:166,169,182`). `test_one_observation_cannot_earn_level_five`. No confidence bound on the failure rate (`:175`) |
| 7 | Untested runtime in a universal claim | **Open** | Fact: runtime-platform has `dimensions: []` (readiness.json `qualification.scopes`), yet "Universal project support" scores 80 in the headline: `test_a_universal_claim_is_not_scored_while_runtime_is_not_assessed` |
| 8 | Same agent authors and approves | **Open, critical** | Fact: the anchor file is mode 600, owned by uid 504, the same UID as this agent. Line 2 says `"line written by the agent on that instruction"`; line 1 is approved by `"<your name>"`, which the check accepts (`readiness_v2.py:87-88` reads `approved_by` only for display). `test_the_agent_cannot_approve_its_own_matrix`. Evidence anchors carry `reviewer_role` as a typed label (`evidence_snapshot.py:180-183`) |
| – | Defect found on the way | **Open, low** | Fact: a matrix whose scored criteria are all approved n/a crashes `readiness_v2.sensitivity` (`round(None)`, `:177`): `test_an_all_na_matrix_does_not_crash_the_evaluator` |

**At review time no evaluator code was changed**, and every hole above was pinned by a strict xfail.
The owner then asked for the fixes; section 9 gives each one's status and test. Because the scripts are
in the governance digest, the fixes void the earlier approval: core-sdlc and security-enforcement read
NOT QUALIFIED (gate `governance` only) until the owner runs `nu-sdlc readiness approve`.

## 1. Scoring model

**Keep v1** unchanged for historical comparison (Fact: `test_v1_for_the_shipped_matrix_is_unchanged` pins
it). Mark it "historical, ungoverned" in its printed line.

**v2 is the decision model; propose v3 with these changes** (each needs owner approval):

1. **Score shown only beside its governance state.** Print `score 80 (UNGOVERNED)` when governance fails.
   Why: today a matrix edit moves the score with no approval (Fact, 1f).
2. **Report a distribution, not a mean, as the headline.** Example: `L4x48, L5x0; 2/3 scopes qualified, 1 not
   assessed`. Why: levels are ordinal (scoring-model.md "Limitations"); a mean of 4.0 hides nothing today only
   because every criterion is at 4 (Fact: v1 80.0 = 48 x L4, scorer output below).
3. **Universal and runtime claims only through an assessed scope.** Move "Universal project support" into
   runtime-platform, or leave it out of the headline until that scope has criteria. Why: challenge 7.
4. **Refuse a malformed matrix:** duplicate ids, an id in `critical` no criterion has, an empty scope that
   names dimensions, all-n/a (crash). Why: 1c and the defect.
5. **Evidence class per criterion** (section 2) printed beside its level, so "level 4 on mocks" is visible.

**Equal dimension weights: rejected as a decision input, kept only in v1.** Reasons. Fact: v1 gives a
criterion weight 2/(criteria in its dimension), 0.29 in Security against 0.50 in a 4-criterion dimension
(scoring-model.md:31-32), so the most security-critical dimension weighs least per criterion. Assumption: no
weighting of an ordinal mean is defensible as a measure; equal criterion weights (v2) are the least arbitrary
summary. The decisions belong to the non-compensable gates (section 3), not to any weighting.

## 2. Evidence requirements by criterion class

Evidence classes. **E0** a typed claim. **E1** a unit test with mocks, fakes or captured fixtures. **E2** a test
against a real local mechanism (a real git repo, a real second OS user, a real pty). **E3** a live external
system observed once (a real GitHub run, a real deployment). **E4** sustained operation under a pre-declared
contract (level 5).

| Class | Criteria | Today | Rests only on mocks or fixtures (Fact unless marked) | Required for a critical criterion |
|---|---|---|---|---|
| Trust boundary | S5, HB3, S3 | E2 for S5/HB3 with `NU_SDLC_TEST_AGENT_USER` (harness only) | none, but the operating deployment is not under it (challenge 2) | E2 plus a deployment check of the machine that produces the evidence |
| Human authority | S1, HB1, HB7, D1, D2 | E1 to E2 | S1: `_open_tty` replaced by a fake terminal (`conftest.py:62,83`); pty tests exist (`test_human_auth.py:420-427`). HB1: env-var path only. Touch ID: not measured | E2 with a mutant that removes the passphrase check failing the named tests |
| Evidence integrity | V1, V2, V5, R4, R5, S7, HB2, HB6 | E2 | V2, V5, S4, S7 are stubbed by the autouse fixture unless the test carries a marker (`conftest.py:34-60`) | E2; the named tests must run with the control on |
| Release and remote evidence | D3, D4 | D3 E1/E2 (local commands only, "Mechanism only"); D4 E3 once, replayed as fixtures | D3: no real environment (readiness.json D3 `limitations`). D4: captures in `nu_sdlc/tests/fixtures/gh_ci_live`, one repo, one run | E3 repeated, and E4 for level 5 |
| Supervisor and model use | E4, C4, M5, O4 | E1 | E4, C4, M5: fake `claude` on PATH (`test_supervisor.py:2,19`). O4: stub case runner (`test_eval_gate.py:5`); G22 | E3: one live supervised run per release |
| Planning, graph, index, detection | R1-R3, A1-A4, E1-E3, U1-U5, O1-O3, C1-C3, M1-M4 | E2 on real git repos | U-dimension on macOS/Python 3.13 only (`.python-version` says 3.12; Fact) | E2; U-claims need runtime-platform criteria |

Rule: a criterion's level is capped at 3 while its evidence class is E0 or E1 alone and it is critical.
(Proposal, owner approval.)

## 3. Mandatory qualification gates

**Currently approved (Fact: readiness.json `qualification` 1.0.0, unchanged by this review).** Every hard blocker
gates every assessed scope; critical R4, E2, V1, V2, V3, D1 at 4 (core-sdlc); S1, S2, S3, S7 at 4
(security-enforcement); critical dimensions Verification, Release and Security at a minimum of 3; governance
digest anchored; `status` approved.

**Proposed in addition.** P1 to P4 are in force in the evaluator (section 9). P5, P7 and P8 are in force
too (section 10). The owner approved P6 in chat on 2026-12-11 (qualification 1.1.0):

| Id | Gate | Why |
|---|---|---|
| P1 | **Evaluator integrity:** the digest also covers every `conftest.py`, `pytest.ini`, `tox.ini`, `setup.cfg`, `pyproject.toml` and `.python-version` in the repo; the runner strips `PYTEST_ADDOPTS`, `PYTEST_PLUGINS` and runs with `--confcutdir=nu_sdlc/tests`. **Done** except `.python-version` and `--confcutdir` (every conftest is hashed instead) | 1b |
| P2 | **Matrix well-formed:** unique ids, every critical id present, no all-n/a scope. **Done** (all-n/a no longer crashes; a scope whose criteria are all approved n/a still has score None and is not refused) | 1c, defect |
| P3 | **Approval identity:** a governance or evidence anchor counts only when signed by a key the agent's OS user cannot read (the Touch ID keychain key via `human.authorize`, or an off-machine signed commit). **Done** through `human.authorize`; the gate cannot check the check value (section 9) | 8 |
| P4 | **Approval supersession:** only the latest governance line counts; an older digest is void. **Done** | 5 |
| P5 | **Deployment gate for HB3/S5:** qualification of security-enforcement requires that the evidence was produced on a machine where the state folder belongs to the state owner and the agent runs as another UID (`service check` output, anchored) | 2 |
| P6 | **S5 and E5 critical in security-enforcement** (scoring-model.md:99 left it open) | a separate agent UID is the only real boundary (threat-model.md:33-34) |
| P7 | **Evidence-class floor:** a critical criterion whose named tests are E1 only cannot count at 4 | 4 |
| P8 | **runtime-platform** must be assessed before any claim includes "universal" | 7 |

Non-compensable: every gate above fails its scope whatever the score.

## 4. Independent-review policy

- **Fact.** The same agent family wrote the code, the tests, the adversarial tests, the matrix states and at
  least one governance anchor line (anchor file line 2). gap-register.md G11 is still open.
- **A same-model review counts as nothing** for: hard blockers, critical criteria, governance approval,
  level-5 validation samples, and any change to `scripts/` or the matrix. It may find defects (this review
  did); it may not raise a level, close a gap or approve.
- **Who may review what (proposal):**
  - Governance and thresholds: the owner only, through an action an agent cannot perform (P3).
  - Critical security criteria (S1-S7, HB1-HB8): a human security reviewer or a different vendor's model
    working from the code, not from this review; findings recorded with reviewer identity proven by P3.
  - Level-5 validation samples: a human other than the one who built the snapshot when possible; the
    `reviewer_role` must map to an enrolled human name, not a free label.
  - Non-critical criteria: a different vendor's model is enough to move `reviewer` off `unreviewed`.
- The `reviewer` field must be governed (in the digest) and must name a proven identity; until then it is
  display text (Fact, 1d).

## 5. Level-5 evidence policy

Keep `evidence-model.md`, plus these (proposals; the evaluator floors are owner decisions):

1. **Evaluator floors** that no contract can lower: `min_opportunities >= 30`, `min_period_days >= 30`,
   `sample_size >= 5`, `max_evidence_age_days <= 30`. Why: challenge 6.
2. **Statistical bound.** Accept a failure rate only when its 95% upper bound (Clopper-Pearson, or the rule
   of three for zero failures, 3/n) is within `max_failure_rate`; for `max_failure_rate 0.0` state the bound
   instead (n=60 gives about 5%). Assumption: the proposed contracts' 60 and 150 look chosen this way; no
   file says so.
3. **No cut before in-window events.** `verify` refuses a snapshot when any ledger line after its cut has a
   `ts` on or before `end`. Why: challenge 5.
4. **Anchor written by a proven human** (P3), recorded with the snapshot.
5. **Registry pinned.** The snapshot records the registry path and its sha256; `NU_SDLC_PROJECTS` set by the
   caller must match. Fact: the registry location is an environment variable (`projects.py:32-33`).
6. **Self-asserted sources stay refused**: no level 5 from canary runs the agent starts (evidence-model.md IG4
   already says so).
7. **`declared` proven by git**: the contract's first commit date, not the typed `declared` (Fact: today an
   empty `declared` passes the string comparison at `evidence_snapshot.py:160`).

## 6. Core, runtime and platform qualification

- **Core SDLC** (scope core-sdlc): the delivery state machine, gates and evidence rules, on the one
  supported runtime and OS, qualified by the approved gates plus P1-P4. It says nothing about other runtimes.
- **Security enforcement** (scope security-enforcement): the controls hold against an agent running as a
  different OS user from the state owner. Qualified only with P5: proven in the deployment that produced the
  evidence, not only in a harness. Under one UID the honest status is "mechanism qualified, deployment not".
- **Runtime** (new scope criteria): per runtime (Claude Code, Codex, Gemini, Hermes), the seven stages of
  runtime-compatibility.md; a runtime qualifies at stage 6 with a live lifecycle test. Today: Claude Code
  partial, others none (Fact: runtime-compatibility.md:24-30).
- **Platform** (new scope criteria): per OS and Python version, the full suite passing in CI on that
  platform. Today: macOS + Python 3.13 only (Fact: gap-register G13, G23).
- **Universal readiness** may be claimed only as "core + security on {listed runtime x platform}". Never
  bare.

## 7. Gap register, re-measured 2026-12-11 at `1b1db88`

| Id | Gap | Severity | Evidence | Status |
|---|---|---|---|---|
| R1 | The agent's UID can write the governance and evidence anchor file; an agent did write a line | Critical | Fact: `ls -la ~/.config/nu-sdlc` (owner: the owner's account, mode 600), `id` (uid 504 for this session); anchor line 2; `test_the_agent_cannot_approve_its_own_matrix` | fixed for approvals (section 9, F1): a line in the file approves nothing; the gate holds no secret, `human audit` finds a same-UID forgery |
| R2 | pytest configuration outside `nu_sdlc/tests` changes outcomes and is not in the digest | Critical | `test_a_root_conftest_that_rewrites_outcomes_voids_the_approval` | fixed (F2) |
| R3 | The operating deployment is single-UID: no service runs, state owned by the agent's UID; HB3 is a harness result | Critical | Fact (observed): `ps` shows no service; `ls -la ~/nu-sdlc/nu-sdlc` | open (owner). Since section 10 the P5 gate measures it and fails security-enforcement |
| R4 | Old governance approvals never expire; placeholder approver accepted | High | `test_a_superseded_governance_approval_does_not_come_back`; anchor lines 1, 3 (`<your name>`) | fixed (F3): only the latest approval counts; `approved_by` text no longer approves |
| R5 | Same-model authorship and review of critical evidence | High | G11; section 4 | open |
| R6 | HB1's first named test passes without the passphrase check | High | `test_hb1_named_test_kills_a_mutant_without_the_passphrase_check` | fixed (F7) |
| R7 | Duplicate criterion ids satisfy a critical gate | High | `test_a_duplicate_criterion_id_cannot_satisfy_a_critical_gate` | fixed (F4) |
| R8 | Snapshot cut hides in-window failures | High (no contract is active, so no effect today) | `test_a_snapshot_cannot_cut_failures_out_of_its_own_window` | fixed (F5) |
| R9 | No evaluator floor for level-5 contracts | High (no effect today) | `test_one_observation_cannot_earn_level_five` | fixed (F5): fixed minimums; no confidence bound yet |
| R10 | Touch ID / keychain path not measured | Medium | `test_the_touch_id_path_is_measured_by_some_criterion`; just merged (`94f8158`) | fixed (section 10, F11) |
| R11 | One service session acts as any agent name | Medium (stated residual) | `test_one_session_cannot_log_as_two_different_agents`; threat-model.md:48 | accepted residual, unscored |
| R12 | Universal support scored with runtime not assessed | Medium | `test_a_universal_claim_is_not_scored_while_runtime_is_not_assessed` | fixed (section 10, F10) |
| R13 | Untyped claim fields printed as fact (`reviewer` etc.) | Medium | `test_a_typed_reviewer_claim_is_governed` | fixed (F7): in the digest; identity of a reviewer still unproven |
| R14 | Autouse fixture stubs five controls in unmarked tests | Medium | `conftest.py:34-60` | open (needs a per-criterion check) |
| R15 | No level-5 evidence; 3 of 48 contracts measurable | High | scorer output; evidence-model.md:143 | blocked (time, owner) |
| R16 | D3 has no real environment; D4 one live run, replayed as fixtures | High | readiness.json D3, D4 `limitations` | blocked (owner) |
| R17 | All-n/a matrix crashes v2 | Low | `test_an_all_na_matrix_does_not_crash_the_evaluator` | fixed (F6) |
| R18 | Stale docs: scoring-model.md says 77.1, status proposed; `CHATGPT-REVIEW-BRIEF.md` does not exist | Low | scoring-model.md:34,80,192; `ls docs/audit-100-readiness` | fixed: scoring-model.md updated |
| R19 | Python 3.10-3.12, Linux, Windows not run | Medium | G13, G23, G24 | open |

Gaps G1-G26 in gap-register.md keep their rows; R1, R3 refine G1/G15, R5 is G11, R15 is G10, R19 is G13/G23.

## 8. Roadmap to qualification (dependency order)

| Step | Work | Owner decision needed |
|---|---|---|
| 1 | Fix R2, R7, R17 and P4 in `scripts/` with the xfails turned into passing tests | **Yes**: any evaluator edit voids the current approval; the owner re-approves after reading the diff |
| 2 | Run the agent as `nu-agent` (uid 401) for real work, start the state service as the owner, and record `service check` (R3, P5) | **Yes**: sudo setup, and accepting the workflow cost |
| 3 | Move governance and evidence anchors behind `human.authorize` with Touch ID, or to an off-machine signed commit (R1, P3) | **Yes**: which root of trust |
| 4 | Approve the proposed gates P1-P8 as qualification 1.1.0 | **Yes**: thresholds are the owner's |
| 5 | Name tests for the Touch ID path; add a mutant check for HB1 and every critical criterion (R6, R10, G16) | No (engineering), but the matrix change needs re-approval |
| 6 | Independent review of critical criteria by a human or another vendor (R5) | **Yes**: who, and budget |
| 7 | Runtime-platform criteria: Linux and Python 3.10-3.12 in CI on the public repo (R12, R19) | **Yes**: CI route (private Actions is billing-blocked) |
| 8 | D3 real environment, D4 repeated live runs (R16) | **Yes**: an environment and spend |
| 9 | Activate the 3 measurable level-5 contracts with evaluator floors, then run 30-90 days (R8, R9, R15) | **Yes**: contract approval, then time |

Qualification of security-enforcement should be read as "mechanism only" until steps 2 and 3 are done
(Assumption: the owner accepts this wording; today the scorer prints QUALIFIED).

## Scorer run at review time (Fact, this worktree before the fixes, `NU_SDLC_TEST_AGENT_USER=nu-agent`)

```
v1: 8.0 (L4.0) in all 10 dimensions; total 80.0 / 100 (matrix v1.5.0)
blockers HB1-HB8: hold
tests: 236 passed, 0 failed, 0 missing
v2: score 80 / 100, equal per criterion
  governance digest 82c4536e…d532: approved (approved by Fayaz)
  every dimension: score 80, min L4 (48 x L4)
  core-sdlc: QUALIFIED (score 80)
  security-enforcement: QUALIFIED (score 80)
  runtime-platform: not assessed
  level 5: 0 criteria; none has verified evidence
```

Reading it with this review's findings. QUALIFIED is what the approved gates compute on this machine, with
the cross-UID tests run against `nu-agent` (uid 401). It does not show:

- that the operating deployment separates UIDs (R3);
- that the approval came from a human (R1);
- that the outcomes cannot be steered from outside the digest (R2).

## 9. Fixes after the review (2026-12-11, same day; same model family, so not independent)

Each fix turned its strict xfail into a passing test in `test_readiness_adversarial_review.py`. 13 of the 16
xfails are closed; 3 stay open on purpose.

| Fix | Hole | What changed | Test (now passing) |
|---|---|---|---|
| F1 | P3, R1, challenge 8: self-approval | New human-only command `nu-sdlc readiness approve` (`nu_sdlc/approvals.py`, `cli.py`): it computes the digest, calls `human.authorize` (action `readiness-approve`, scope `governance=<digest>`; passphrase or Touch ID through the keychain helper) and writes one ledger record citing the nonce. `readiness_v2.governance` accepts an approval only when that record holds under the checks `human.problems` makes (same action and scope, enrolled human, nonce used once, within ten minutes). Level-5 anchors the same way (`--anchor <file>`, scope `evidence=<sha256 of the line>`; the line is appended with its `auth`). A line in the anchor file approves nothing and is reported as such. Added to the guard's human-only lists (`human.HUMAN_ONLY`, `_hooks/block_handwritten_state.py`, `_hooks/fallback.py`). `--governance-line` removed | `test_the_agent_cannot_approve_its_own_matrix`; `test_readiness_model.py`: `test_a_line_in_the_anchor_file_approves_nothing_whoever_can_write_it`, `test_an_approval_record_without_a_matching_authorization_approves_nothing`, `test_readiness_approve_is_human_only_and_records_the_digest_of_the_checkout`, `test_an_anchor_line_written_without_a_human_authorization_earns_nothing`; `test_fail_closed.py` fallback payload |
| F2 | P1, R2, challenge 1b | The digest covers every `conftest.py` in the repository (hidden folders and nested repositories left out) and the root `pyproject.toml`, `pytest.ini`, `setup.cfg`, `tox.ini` (whole files). The runner drops `PYTEST_ADDOPTS` and `PYTEST_PLUGINS` | `test_a_root_conftest_that_rewrites_outcomes_voids_the_approval`, `test_pytest_configuration_outside_the_test_folder_is_governed[4]` |
| F3 | P4, R4 | Only the latest governance approval counts; a newer one for another digest supersedes every older one | `test_a_superseded_governance_approval_does_not_come_back` |
| F4 | P2, R7, challenge 1c | `readiness_v2.malformed`: repeated criterion ids, a criterion without `id` or `state`, non-string test ids, repeated or missing dimension names, a scope naming an unknown dimension or critical criterion. A malformed matrix fails every assessed scope (gate `matrix`, with the reason); a repeated id's lowest row decides its critical gate | `test_a_duplicate_criterion_id_cannot_satisfy_a_critical_gate` |
| F5 | R8, R9, challenges 5, 6 | Level 5: a snapshot whose ledger cut leaves out an event dated on or before its `end` carries that as a problem and is refused. Evaluator minimums no contract can lower: 30 opportunities, 30 days, 5 sampled items, evidence at most 30 days old. `evidence_snapshot.py --end` defaults to yesterday | `test_a_snapshot_cannot_cut_failures_out_of_its_own_window`, `test_one_observation_cannot_earn_level_five` (both with a real human-approved anchor, so the refusal is the fix, not a missing anchor) |
| F6 | R17 | `sensitivity` and `report` handle a matrix with no scored criterion | `test_an_all_na_matrix_does_not_crash_the_evaluator` |
| F7 | R13, R6 | Every criterion field is in the digest (`reviewer`, `capability`, `provenance`, `limitations`, `verification_method`, ...). HB1's named test `test_agent_process_is_refused_by_the_code_path` now also runs each authorize-backed action with `CLAUDECODE` cleared, so the terminal and passphrase check is what it measures | `test_a_typed_reviewer_claim_is_governed[5]`, `test_hb1_named_test_kills_a_mutant_without_the_passphrase_check` (runs the named test against the mutant and requires it to fail) |

**Still open (strict xfail kept):**

- R11 `test_one_session_cannot_log_as_two_different_agents`: stated residual of the service design.
- R10 `test_the_touch_id_path_is_measured_by_some_criterion`: naming the keychain tests in a criterion is
  a matrix change; proposal below.
- R12 `test_a_universal_claim_is_not_scored_while_runtime_is_not_assessed`: changes what the headline
  score means; owner decision (section 1, item 3).

**What F1 does not give.** The gate holds no secret, so it cannot check an authorization's check value.
An authorization forged by a process of the same OS user, written straight into the ledger with a matching
record, passes the gate; the owner's audit command (passphrase or Touch ID) recomputes the check value and
finds it. The fix moves self-approval from "one write to a file" to "a forged ledger entry that the
owner's next audit or human-only action reports". Real separation still needs R3 and P5.

**Proposals P5 to P8, as written before section 10 implemented them** (R10 and R12 above are closed
there; R11 stays open):

- **P5, deployment gate.** Add a gate `deployment` to security-enforcement: it holds only when an
  approved evidence anchor carries a `service check` result from the machine that produced the evidence
  (state folder owned by the state owner, agent running as another UID). Until then the report prints
  "mechanism qualified, deployment not".
- **P6, S5 and E5 critical.** Add `"S5": 4` to security-enforcement and `"E5": 4` to core-sdlc in
  `qualification.critical`. Today both are at 4 with the agent user set, so this changes no status; it
  stops a later regression from passing.
- **P7, evidence-class floor.** Add an `evidence_class` field (E0 to E4, section 2) per criterion, in the
  digest; the evaluator caps a critical criterion at 3 while its class is E0 or E1.
- **P8, runtime-platform first.** Give runtime-platform criteria (per OS and Python version, the suite in
  CI on that platform) and move "Universal project support" into that scope; until then leave it out of
  the headline (closes R12).
- **R10.** Name `nu_sdlc/tests/test_human_keychain.py` tests under S1 (`tests`) and its refusal tests
  under `adversarial`; the next approval covers it.

**Results after the fixes (Fact, this worktree).** Full suite in 8 shards with
`NU_SDLC_TEST_AGENT_USER=nu-agent`: 3,141 passed, 1 skipped (the manual Touch ID round trip), 3 xfailed
(the three above). Scorer:

```
v1: 8.0 (L4.0) in all 10 dimensions; total 80.0 / 100 (matrix v1.5.0)
blockers HB1-HB8: hold
tests: 236 passed, 0 failed, 0 missing
v2: score 80 / 100, equal per criterion
  governance digest 2c796a9c…b261b: NOT approved (no governance approval in the ledger; a human runs
  `nu-sdlc readiness approve`)
  every dimension: score 80, min L4 (48 x L4)
  core-sdlc: NOT QUALIFIED (score 80): governance only
  security-enforcement: NOT QUALIFIED (score 80): governance only
  runtime-platform: not assessed
  level 5: 0 criteria; none has verified evidence
```

The digest changed because the scripts, tests and conftest changed; the earlier approval was a line in
the anchor file, which no longer counts in any case.

**Owner next step.** Read the diff, then in `~/nu-sdlc` approve the new digest with Touch ID
(owner-actions.md B1 has the command and the one-time `init` and `enroll` steps for this checkout), then
run the audit.

## 10. P5, P7, P8 and R10 (2026-12-11, same day; same model family, so not independent)

The owner asked for evaluator code for P5, P7 and P8 and for R10. In chat they answered yes to each of the
three matrix diffs shown to them: the keychain tests under S1, S5 and E5 made critical (P6), and
`evidence_class` E2 on the twelve critical criteria. Matrix 1.5.0 became 1.6.0, and qualification 1.0.0
became 1.1.0. Nothing else in `readiness.json` changed: no blocker, state or threshold was lowered or
removed.

| Fix | Hole | What changed | Test |
|---|---|---|---|
| F8 | P5, R3, challenge 2 | `readiness_v2.deployment(root)` reads the state folder's owner, the state service marker (`nu-sdlc/.ledger/service.json`), and the agent account its runner names (`sudo ... -u <user> --`). It fails when the marker is missing or names another owner, when the runner's account does not exist, is root or is the owner, when anything in the state folder is another user's or writable by others, and when an agent process (`CLAUDECODE=1`) runs as the state owner. The new gate `deployment` fails security-enforcement when the deployment is not separated, or was not checked. Limit: an owner-account process can write these files, so a pass states what the files say and is not a proof | `test_a_single_account_deployment_does_not_qualify_security_enforcement`, `test_a_service_marker_that_does_not_separate_the_accounts_is_refused[5]`, `test_a_separated_deployment_passes_and_an_agent_running_as_the_owner_does_not`, `test_the_real_deployment_of_this_checkout_reports_what_it_is` |
| F9 | P7, challenge 4 | Each criterion may carry `evidence_class` (E0 to E4, section 2; any other value makes the matrix malformed). In a critical gate, a criterion below E2 counts at most level 3, and an undeclared class counts as E1. The class is the matrix author's claim and sits in the digest | `test_a_critical_criterion_on_mocks_alone_does_not_count_at_four[6]`, `test_an_unknown_evidence_class_is_a_malformed_matrix` |
| F10 | P8, R12, challenge 7 | While its scope (runtime-platform) is not assessed, a dimension that claims universal support ("Universal project support") is left out of the v2 score and out of both sensitivity weightings. Its row prints "not scored". A matrix that drops the scope does not get the claim back. The equal-dimension weighting is now a mean, so it stays out of 100. v1 is unchanged | `test_a_universal_claim_is_not_scored_while_runtime_is_not_assessed` (xfail removed), `test_a_universal_claim_cannot_lift_the_score_and_counts_once_runtime_is_assessed` |
| F11 | R10 | S1 names the keychain tests: one under `tests`, four under `adversarial`. Its `limitations` text says they use the real Swift helper with a test keystore, the real keychain round trip is manual, and they skip (count missing) off macOS or without `/usr/bin/swiftc` | `test_the_touch_id_path_is_measured_by_some_criterion` (xfail removed) |
| P6 | owner decision | `qualification.critical`: `"E5": 4` in core-sdlc, `"S5": 4` in security-enforcement | covered by the shipped-matrix tests |

**Still open (strict xfail kept):** R11 `test_one_session_cannot_log_as_two_different_agents`. This is a
residual risk of the service design and is not scored. threat-model.md ("Several agents under one UID")
states it. Binding a session to one agent name would close it.

**Results (Fact, this worktree, `NU_SDLC_TEST_AGENT_USER=nu-agent`).** Readiness test files: 187 passed,
1 skipped (the manual Touch ID round trip), 1 xfailed (R11). The full suite results are in the commit
message. Scorer:

```
v1: 8.0 (L4.0) in all 10 dimensions; total 80.0 / 100 (matrix v1.6.0)
blockers HB1-HB8: hold
tests: 241 passed, 0 failed, 0 missing
v2 (qualification model 1.1.0): score 80 / 100
  governance digest 67a97833…bd26: NOT approved (latest approval is for 2c796a9c…)
  deployment: NOT separated (this agent process runs as the state owner (uid 504); no state service marker)
  Universal project support: not scored (runtime-platform not assessed); every other dimension 80, min L4
  core-sdlc: NOT QUALIFIED (score 80): governance only
  security-enforcement: NOT QUALIFIED (score 80): governance, deployment
  runtime-platform: not assessed
  level 5: 0 criteria; none has verified evidence
```

The score is unchanged at 80, because all 48 criteria are at level 4. When the owner re-approves the
digest, core-sdlc qualifies. security-enforcement stays NOT QUALIFIED until the deployment separates the
accounts (section 8, step 2). That is the honest status of this machine: the mechanism is qualified and
the deployment is not.

**Owner next step.** This change edits `scripts/`, two test files and `readiness.json`, so the digest
changes. After the merge, in `~/nu-sdlc` on the merged `main`, approve the new digest again (owner-actions.md
B1), then run the audit.
