# Readiness scoring model (v1 kept, v2 added)

Source: `scripts/readiness.py` (v1 and the runner), `scripts/readiness_v2.py` (v2),
`docs/platform/readiness.json` (matrix 1.5.0, `qualification` block 1.0.0, approved by the owner on
2026-12-11). Run:
`python3 scripts/readiness.py [--json out.json] [--evidence snapshot.json] [--sensitivity]`.

Labels: **Fact** is what the code does or what a run printed. **Assumption** is a choice the model makes
that a reviewer may reject. **Open** is a question nobody has answered yet.

## Levels (both versions)

| Level | Meaning |
|---|---|
| 0 | `missing`, or an unknown state, or `na` without an approved reason |
| 1 | `designed`, not built |
| 2 | built, but no named test, or a named test fails, is missing, skips or is an expected failure; `partial` is capped here |
| 3 | every named test passes |
| 4 | level 3, and adversarial tests are named and pass |
| 5 | level 4, and the criterion's active `evidence_contract` is met by an anchored evidence snapshot the evaluator recomputes ([evidence-model.md](evidence-model.md)) |

**Fact.** Up to matrix 1.3.0, level 5 was given when a criterion's `sustained` field was non-empty, so
typed text would earn it. That path is removed; `sustained` is ignored. No criterion ever carried the
field, so no historical score changes. Two existing tests that asserted the old path
(`test_readiness.py`) now assert the opposite.

**Fact.** No criterion has level-5 evidence today. No criterion carries an `evidence_contract`.

## v1 (unchanged, kept reproducible)

- Dimension points = `round(10 x mean level / 5, 1)`; total = `round(sum of dimension points, 1)`.
- Each of the 10 dimensions weighs 10 points, so a criterion's weight is `2 / (criteria in its dimension)`:
  0.29 in Security (7 criteria), 0.40 in a 5-criterion dimension, 0.50 in a 4-criterion one.
- A failing hard blocker only denies "100/100".
- **Fact.** For the current matrix (1.5.0), with the cross-UID tests run as `nu-agent`: **80.0** (all 48
  criteria at level 4; no level 5). Without a second OS user the cross-UID tests skip, count missing, and
  HB3 fails. A test (`test_v1_for_the_shipped_matrix_is_unchanged`) pins v1 on the historical matrix 1.3.0
  (fixture `readiness-1.3.0.json`): **77.1**, every dimension's points, the denial list and the v1 JSON
  keys.

Known defects of v1, left in place so the number stays comparable: a mean over ordinal levels; equal
dimension weights; weight that depends on dimension size; strong dimensions hide a level-1 security
criterion; one decimal claims more precision than the levels have.

## v2 (the qualification model)

Printed after v1 and written under the `v2` JSON key. v1 keys are untouched.

### Score

`score = 100 x (sum of levels of scored criteria) / (5 x number of scored criteria)`, every criterion one
equal weight. An `na` criterion with `na_reason` and `na_approved_by` is left out; any other `na` counts 0
(as in v1).

**Rounding.** The headline and per-dimension scores are whole numbers, rounded half up. `score_exact`
(two decimals) is kept in the JSON for audit only.

**Assumption.** Equal criterion weights are the default because they remove v1's dependence on dimension
size. They do not fix the ordinal-mean problem: the score is a summary, not a measurement. The gates
below carry the decisions. No weight was chosen to raise the score: on matrix 1.3.0 equal criterion
weights gave 77.08 against v1's 77.14 exact; on 1.5.0, with every criterion at level 4, both give 80.

### Per dimension

Each dimension reports its whole-number score, its level distribution (for example `L1x1 L4x6`) and its
minimum level. The minimum is what the critical-dimension gate reads.

### Criterion metadata (all optional in `readiness.json`)

| Field | Filled from |
|---|---|
| `capability`, `evidence` (refs), `provenance`, `limitations` | the matrix only; empty when absent |
| `last_verified` | the run date, when at least one named test of the criterion ran; else empty |
| `verification_method` | the matrix; else `evidence-contract` at level 5, `automated-test` when tests are named, else empty. A value outside `automated-test`, `evidence-contract`, `manual` is shown as `invalid: ...` |
| `reviewer` | the matrix; default `unreviewed` |
| `level5` | why the criterion is not at level 5 (`insufficient evidence: ...`, `not applicable: ...`) |

No value is invented. Every field of a criterion, these included, is in the governance digest, so a
typed `reviewer` or `limitations` needs the owner's approval like a state change.

### Qualification gates (non-compensable)

Defined in `readiness.json` under `qualification` (version 1.1.0: 1.0.0 approved by the owner on
2026-12-11, and S5 and E5 made critical on the owner's yes the same day, review P6). A malformed matrix (a repeated criterion id, a criterion without `id` or `state`, a scope
naming a dimension or critical criterion the matrix does not have) fails every assessed scope with the
reason, and a repeated id's lowest row decides its critical gate. A scope is
**QUALIFIED** only when every gate passes; one failing gate makes it **NOT QUALIFIED** whatever the score.
Each scope also shows its own whole-number score, for information only.

1. **Hard blockers.** Every hard blocker gates every assessed scope.
2. **Critical criteria.** A control whose failure lets work bypass a human, or pass on forged or
   weakened evidence, must be at **level 4**. An `na` critical criterion fails.
3. **Critical dimensions.** Every criterion in a critical dimension must be at **level 3** or above
   (named tests pass; nothing partial or only designed).
4. **Evidence-class floor (review P7, in the evaluator).** A critical criterion counts at most level 3
   for its gate unless its `evidence_class` is E2 or above (E2 a real local mechanism, E3 a live external
   system, E4 sustained operation; E1 mocks or fixtures, E0 a typed claim). An undeclared class counts as
   E1. The class is the matrix author's claim, in the digest; the owner approved E2 for the twelve
   critical criteria on 2026-12-11.
5. **Deployment (review P5, in the evaluator, security-enforcement only).** The scope qualifies only when
   the deployment runs the agent under another OS account than the state owner:
   `readiness_v2.deployment` reads the state folder's owner, the state service's marker
   (`nu-sdlc/.ledger/service.json`) and the agent account its runner names, and fails when an agent
   process (`CLAUDECODE=1`) runs as the state owner. Those files are writable by the owner's account, so
   a pass states what the files say, not a proof; a failure is final.

| Scope | Dimensions | Critical criteria (min level) | Critical dimensions (min level) |
|---|---|---|---|
| core-sdlc | Requirements; Architecture; Execution; Verification; Release | R4, E2, E5, V1, V2, V3, D1 (4) | Verification, Release (3) |
| security-enforcement | Security and trust boundaries | S1, S2, S3, S5, S7 (4) | Security (3) |
| runtime-platform | none | none | none: reported **not assessed**, never a score |

**Assumption.** Thresholds 4 and 3 come from the rule in the matrix's `rules` text, not from the current
levels. Recovery, AI cost and Observability are in the overall score but in no scope. "Universal project
support" is left out of the v2 score and its sensitivity while runtime-platform is not assessed (review
P8); v1 still counts it, unchanged.

### Result on the current matrix (Fact, matrix 1.6.0, run on 2026-12-11, `NU_SDLC_TEST_AGENT_USER=nu-agent`)

All 48 criteria are at level 4. The v2 score is 80, with "Universal project support" not scored. Level 5:
0 criteria. 241 named tests passed. core-sdlc is NOT QUALIFIED on `governance` only, because the
scripts, tests and matrix changed (model review section 10). security-enforcement is NOT QUALIFIED on
`governance` and `deployment`: this machine runs the agent as the state owner, and no state service
runs. runtime-platform is not assessed. After the merge, the owner approves the new digest again
(owner-actions.md B1).

## Governance approval (added after review)

The qualification gates, the hard blockers and each criterion's `state` and evidence live in
`readiness.json`, which the matrix author (an agent, today) can edit. Without a check, an author could:

- remove a blocker;
- lower a threshold;
- promote `partial` to `implemented`;
- declare a criterion `na`;

and then qualify on their own claims.

**The rule.** `readiness_v2.governance_digest` is a sha256 over:

- the `hard_blockers`;
- the `qualification` block;
- every criterion whole, with its dimension (state, evidence, n/a fields, and the printed claims:
  `reviewer`, `capability`, `provenance`, `limitations`, `verification_method`);
- with the repository root: every named test file, every non-test file under `nu_sdlc/tests` (conftest,
  helpers, fixtures), every `conftest.py` in the repository (hidden folders and nested repositories
  left out), the root `pyproject.toml`, `pytest.ini`, `setup.cfg` and `tox.ini` (whole files), and the
  three scorer scripts. The runner also drops `PYTEST_ADDOPTS` and `PYTEST_PLUGINS` from its environment.

A scope can be QUALIFIED only when both of these hold:

1. **Governance approved.** The latest governance approval in the repository's ledger names the current
   digest, and the authorization it cites holds. A human makes it with `nu-sdlc readiness approve`
   (human-only, in the guard's list): the command computes the digest, calls `human.authorize` (action
   `readiness-approve`, scope `governance=<digest>`; the passphrase, or Touch ID through the keychain
   helper), and writes one ledger record citing the nonce (nu_sdlc/approvals.py). The evaluator accepts
   it only under the checks `human.problems` makes for every human-only effect: the same action and
   scope, an enrolled human, the nonce used once, at most ten minutes between them. Only the latest
   approval counts: a newer one for another digest supersedes every older one. A line in the anchor
   file approves nothing; it is read only to say so. Otherwise the gate `governance` fails.
2. **Thresholds approved.** `qualification.status` is `approved`. Otherwise the gate `thresholds` fails.

Any edit to a governed input changes the digest and voids the approval.

**Limits.**

- The gate holds no secret, so it cannot check the authorization's check value. An authorization forged
  by a process of the same OS user, written straight into the ledger, passes the gate; `nu-sdlc human
  audit` (passphrase or Touch ID) finds it. S5 (a separate state owner) closes it for real.
- Plugins installed in the Python environment, `PYTHONPATH`, `sitecustomize` and `.python-version` are not
  in the digest.
- The score itself is not gated. Only qualification is.

**Tests.** `test_readiness_model.py` (governance section) and `test_readiness_adversarial_review.py`:
every governed edit changes the digest; no approval means NOT QUALIFIED; an authorized approval
qualifies and a later edit voids it; a line in the anchor file, a record citing no authorization or an
authorization for another scope approves nothing; a superseded approval does not come back; the CLI is
human-only.

## Sensitivity (`--sensitivity`)

**Fact (matrix 1.3.0; the tables below are from that run).** Equal criterion weights: **77.08**. Equal
dimension weights (v1, unrounded): **77.14**. On 1.5.0, with every criterion at level 4, both are 80.
The choice of weighting would matter more if weak criteria sat in small dimensions.

One criterion moving one level:

| Criteria | Criterion-weighted effect | Dimension-weighted (v1) effect |
|---|---|---|
| any of the 48 | +/-0.42 | Security +/-0.29; 5-criterion dimensions +/-0.40; 4-criterion dimensions +/-0.50 |

Gate effects (a gate that would start or stop failing, shown even while HB3 keeps the scope NOT QUALIFIED):

| Move | Effect |
|---|---|
| R4, E2, V1, V2, V3 or D1 down one level | core-sdlc gains a failing critical gate |
| S1, S2, S3 or S7 down one level | security-enforcement gains a failing critical gate |
| S5 up one level (to 2) | no gate change: the Security gate needs 3 |
| D3 or D4 up one level | no gate change: the other one still holds the Release minimum at 2 |
| any other single move | no gate change |

**Fact.** No single one-level move qualifies any scope. HB3 must hold, D3 and D4 must both reach 3, and
S5 must reach 3 before core-sdlc and security-enforcement can qualify.

## Limitations

- Levels are ordinal; any mean of them is a convenience. Use the gates and distributions for decisions.
- States are the matrix author's claim; the score only checks them against tests that run now.
- A test can be green and still weak; adversarial tests reduce this, they do not remove it.
- The owner approved the qualification thresholds on 2026-12-11; each later digest needs
  `nu-sdlc readiness approve` again.
- The v2 score leaves out "Universal project support" until runtime-platform is assessed (review P8). The
  v1 total still includes it.
- Evidence classes are typed by the same model family that wrote the tests; the owner's approval of the
  digest is what makes them count.
- The deployment gate reads files an owner-account process can write. It shows the deployment's shape,
  not a proof of separation.
