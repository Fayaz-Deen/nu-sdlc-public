# Level-5 evidence model

Source: `scripts/evidence_snapshot.py` (build and verify), `scripts/readiness.py --evidence <snapshot>`,
tests in `nu_sdlc/tests/test_readiness_model.py`. Labels: **Fact**, **Assumption**, **Open** as in
[scoring-model.md](scoring-model.md).

**Fact. No criterion has level-5 evidence today.** No criterion in `readiness.json` carries an
`evidence_contract`, so every criterion reports `insufficient evidence: no evidence contract`. Proposed
contracts for all 48 criteria are kept apart in
[level5-contracts.proposed.json](level5-contracts.proposed.json) (`status: proposed`, which never awards
5); 33 have ledger selectors today ([Instrumentation gaps](#instrumentation-gaps); the generated
[level5-evidence-report.md](level5-evidence-report.md) is regenerated with `scripts/evidence_report.py`).

## What level 5 needs

All of these, checked by the evaluator on every run:

1. The criterion is at level 4.
2. It carries an `evidence_contract` with `"status": "active"`. A `proposed` or any other status never awards 5.
3. An evidence snapshot is given (`--evidence`), its sha256 matches its content, and rebuilding it now
   from the same sources gives the same hash.
4. An anchor line outside every repository names the snapshot's hash and its ledger heads.
5. The contract's own thresholds hold on the snapshot (below).

Otherwise the criterion stays at 4 and the reason is printed: `insufficient evidence: <why>`, or
`not applicable: <reason>` when the contract has `not_applicable` with a `reason` and an `approved_by`.
A human attestation alone (an anchor, a `manual` source, a `reviewer` field, a `sustained` text) never
awards level 5.

## Contract schema (per criterion, no global threshold)

```json
"evidence_contract": {
  "status": "active",
  "source": "ledger",
  "declared": "2026-09-30",
  "window_start": "2026-10-01",
  "opportunity": {"stage": "11", "outcome": ["ok", "fail"]},
  "observation": {"outcome": "ok"},
  "failure": {"outcome": "fail"},
  "max_failure_rate": 0.1,
  "min_opportunities": 20,
  "min_period_days": 30,
  "independent_validation": {"sample_size": 3, "reviewer_role": "qa-lead"},
  "exclusions": {"policy": "what may be excluded and why", "items": [{"id": "<opportunity id>", "reason": "..."}]},
  "shares_evidence_with": [],
  "not_applicable": {"reason": "...", "approved_by": "..."}
}
```

(This example is the test fixture's, not a real criterion's.)

- `opportunity` (the denominator), `observation` (what qualifies) and `failure` are **selectors** over
  ledger events: every key must hold; a list means one of; a key ending in `_prefix` means the field
  starts with the value (with a list, with one of them); a key ending in `_token` means one whole
  whitespace-separated word of the field is the value (`note_token: "reason=fallback"`, a list: one of),
  and `_tokens` needs every listed word. An empty
  selector matches everything, so an empty `failure` counts every
  opportunity as failed.
- An opportunity that matches `failure` is failed. One that matches neither `failure` nor `observation`
  is also failed: an unknown is never a pass.
- `source` must be an allowed kind. Today the only allowed kind is `ledger`; `manual`, `attestation` and
  anything else are refused.
- The window runs from `window_start` to the snapshot's `end`; it must be at least `min_period_days`.
- At least `min_opportunities` counted opportunities (never fewer than the evaluator's own minimum); failed
  divided by that number must not exceed `max_failure_rate`. Counted are every failure and each independent
  observation once (`evidence_snapshot._units`): one verdict about one story or epic counts once, whatever
  commit it ran on; any other event counts once a day for what its note says without its commit and its free
  fields (`evidence_snapshot._FREE_FIELDS`: who, when, under which name), and once ever when it names a
  commit or a session log. So a contract whose events name no story (D1, O4, U3) can need more days than its
  `min_period_days` to fill its sample. A
  refusal (`evidence_snapshot._refusal`) is never counted: it shows the control held, and anyone can cause one
  at no cost. Repeats and refusals stay in the snapshot, marked `uncounted`; they neither fill a sample nor
  lower a failure rate, and a reviewer's sample is taken from the counted ones.
- `independent_validation`: the anchor line must carry, for this criterion, a `reviewer_role` equal to
  the contract's, at least `sample_size` sampled opportunity ids that are in the snapshot, and no
  `disagreements`.

## Anti-cherry-picking rules

- **Pre-declared window and policy.** `declared` must be on or before `window_start`. The contract
  (selectors, thresholds, exclusion policy) is hashed into the snapshot, so changing it afterwards
  breaks the recompute.
- **Every registered repo counts.** The snapshot reads every project in the machine-wide registry
  (`$NU_SDLC_PROJECTS`). A project that is missing, replaced or whose ledger chain is broken makes the
  snapshot fail. A project registered after the snapshot makes the recompute differ, so the snapshot must
  be rebuilt.
- **Failures stay counted.** An exclusion that names a failed opportunity is refused: the row stays
  `failed` and records `exclusion_refused`. Exclusions can only drop non-failures, which can never help a
  failure rate.
- **Every exclusion is listed with a reason**; one without a reason refuses the contract. Exclusions are
  reported per row and in the counts.
- **No silent drops.** Removing an opportunity from a snapshot breaks its hash; re-hashing it breaks the
  recompute.
- **No reuse across unrelated criteria.** If two criteria's snapshots share opportunity ids, each is
  refused unless its contract lists the other in `shares_evidence_with`.

## Snapshot

Built by `python3 scripts/evidence_snapshot.py [--end YYYY-MM-DD] [--out file]`. It is deterministic:
the same sources, contracts and end date give the same bytes.

```text
schema       nu-sdlc-evidence-snapshot/1
end          last day of every window
repos[]      name, ledger_id, root_commit (git), lines (ledger cut), ledger_head (sha256 of the last line), problems
criteria{}   per criterion: source, window, contract_sha256, opportunities[] (id, ts, result, reason or
             exclusion_refused), counts (opportunities, observed, failed, excluded)
sha256       over the canonical JSON (sorted keys, no spaces) without this field
```

An opportunity id is `<ledger_id>:<sha256 of the ledger line>`, so it is unique across projects. Each
ledger is cut at `lines`, so the snapshot still verifies after the ledger grows (append-only).

## Provenance and the anchor

**Why an anchor.** The ledger's hash chain has no secret: a process that can write the file can rewrite
the whole chain (HB3 fails for this reason today). Evidence must not rest only on it. The anchor file
lives outside every repository: `$NU_SDLC_EVIDENCE_ANCHORS`, default
`~/.config/nu-sdlc/evidence-anchors.jsonl`. A path inside nu-sdlc or any registered project is refused.

**The human step (`nu-sdlc readiness approve --anchor <file>`, human-only).** After building a snapshot
and checking the sampled opportunities, a human writes one JSON line to a file:

```json
{"snapshot_sha256": "<sha256>", "ledger_heads": {"<ledger_id>": "<ledger_head>"}, "by": "<name>",
 "anchored_at": "<date>", "validation": {"<criterion>": {"reviewer_role": "<role>", "sampled": ["<id>"], "disagreements": []}}}
```

and runs the command in the nu-sdlc checkout. It asks for the passphrase or Touch ID
(`human.authorize`, action `readiness-approve`, scope `evidence=<sha256 of the line>`), writes a ledger
record citing the nonce, and appends the line with `"auth": "<nonce>"` to the anchor file. The evaluator
matches the hash and the ledger heads (an anchor for another project or another ledger head is refused,
and a snapshot replayed against another registry fails the recompute), and then requires that cited
authorization to hold under the gate's checks (same scope, used once, by an enrolled human). A line
written to the anchor file alone earns nothing (nu_sdlc/approvals.py).

**Evaluator minimums.** A contract may ask for more, never less: 30 opportunities, a 30-day window, 5
sampled items, and evidence at most 30 days old (`evidence_snapshot.MIN_*`, `MAX_EVIDENCE_AGE_DAYS`). A
snapshot whose ledger cut leaves out an event dated on or before its `end` is refused (the cut would hide
in-window failures); build with `--end` at yesterday or earlier (the default).

**Limit.** The gate holds no secret, so it cannot check the authorization's check value: an authorization
forged by a process of the same OS user, written straight into the ledger, passes the gate and is found
by `nu-sdlc human audit`. True independence still needs S5 (OS-level separation) or an off-machine copy.

## Retention

- Keep every anchored snapshot file and the anchor file for as long as any score built on them is cited.
- The ledgers are append-only; a snapshot stays verifiable while each ledger still holds its first
  `lines` lines unchanged and the registry still lists the same projects.
- **Open.** No retention period is set. Archiving or rotating a ledger would make old snapshots
  unverifiable; that needs a rule before any criterion relies on level 5.

## Instrumentation gaps

Found while writing a proposed contract for every criterion
([level5-contracts.proposed.json](level5-contracts.proposed.json); each contract's `gap` names its own).

**Fact. 40 of 48 criteria are measurable: V1 (release re-verify), D3 (post-deploy smoke), D4 (CI state at
the PR head), R4 (`acceptance check` per verify run), A2 (`tier check` per floor run), S4 (`security
checks` per floor run at a covered tier), V3 and V5 (`release review independent=` and `bound=` per Done
story at a release gate), and, since the trust instrumentation below, S1, S5, S6, E2 and D1;
with the planning and execution instrumentation below, R1, R3, E5 and E1, and the cost and operations
instrumentation below, M1, M2 and C2; the release and rollback instrumentation, A1 and D2; the floor's
A4 (`architecture rules` per floor run with `architecture_rules` set), A3 (`codemap index fresh|rebuilt|stale`
per floor run whose architecture check read the codebase index) and V4 (`check states` per floor
run); the routing instrumentation, C1 (`route verdict` per routed failure) and C3 (`conflict routed` per
merge conflict route); O4 (`evals ok|fail` per recorded eval run with a threshold); R5 (`acs_same=` on
R4's `acceptance check` per verify run, shared with R4); R2 (`trace ok|broken` per requirement document at
each 02-04 `ok`); E3 (`merge lease held|overlap` per merge lease taken); U1 (`register verdict` per init
and adopt run); U3 (`cross-project` per state-override check); M4 (`models suggest` per distinct
suggestion); M5 (`provider usage verified|unverified` per provider usage record); U5 (`registry` per
project registry decision); and the supervisor instrumentation, E4 (`supervisor step held|diverged` per
supervisor iteration) and C4 (`supervisor limit` per usage-limit or fast-death decision); and the detection
instrumentation, U2 (`detect judged held|wrong` per detection, judged at its first floor run) and U4 (the
same judgement for the extended ecosystems, `ext_held=`, shared with U2): 40 of 48.**
Each counts only events written under the reserved name `nu-sdlc`, and `nu-sdlc log` refuses those notes
under any name. V1, V3, V5 and D3 are proxies: they judge again downstream what the control decided
earlier. V2 and S7 now log a per-run event (`test guard ran|not-run`, `policy check held|changed`) but stay
unmeasurable: only recorded canaries (IG4) could show them failing. S2 and S3 need an owner decision
(below). All contracts stay `proposed`. The other 8 have no selectors, so even if activated they are
refused (`contract lacks observation, opportunity, failure`).

**Trust instrumentation (2026-12-16).** Each event is written by the CLI at the decision point. A refusal
stands when it cannot be recorded. Refusals any caller can trigger are bounded: one of a kind a minute
(memory.log_refusal; the state service keeps the bound in memory, 30 a minute). No secret, argument,
token or check value is written. `nu-sdlc log` refuses every prefix below under any name
(`cli.cli_evidence_prefixes`).

| Contract | Success / control working | Failure |
|---|---|---|
| S1 human authorization | `auth-check ok action= by= checked= failures=`, `auth-fail`, `auth-refused <action> reason=<no-terminal\|claude-code\|locked-out>` | `auth-check fail …`: the human's own key found an authorization it did not make, a changed or cut-back ledger, a broken chain |
| S5 state service | `service ran op= role= uid= rc= deployment=ok`, `service refused … reason=<code>` | `service refused … reason=deployment`: written only once the deployment is sound again, never through a swapped folder |
| S6 SBOM provenance | `sbom check ok <tag> commit= sha256=` (repo-wide `gate --release`, on a change) | `sbom check fail <tag> commit= reason=<missing\|file-missing\|changed\|exit\|timeout\|shape>` |
| E2 claims | `claim granted by= until=`, `claim refused reason=<fenced\|not-holder>` | `claim conflict by= holder= until=`: a grant while the ledger (not the claims file) shows another live grant |
| D1 release gate | `release record ok <tag> commit= gate=ok gate_at=`, `release record refused reason=`, `release gate ok\|fail … released=no` | `release gate fail commit= released=yes`: a released commit fails its own gate later |

The state service's sqlite audit table and the claims file are not new snapshot source kinds: a ledger
event at the decision point keeps one source, anchored the same way. **Not instrumented (an owner
decision):** S2, because a guard that cannot start Python (the shell fallback) writes nothing and so
cannot record failing open; guard refusals, the fail-closed `reason=fallback` included, are only a
denominator. S3, because an event in the ledger cannot vouch for the ledger: the verdict must live in the
anchor or an off-machine copy, and the snapshot already refuses a broken chain. Tests:
`test_trust_evidence.py`, plus the S5, S6, E2 and D1 sections of `test_state_service.py`,
`test_release_sbom.py`, `test_parallel.py` and `test_completion.py`.

**Planning and execution instrumentation (2026-12-16).** The same rules: written by the CLI at the
decision point under the reserved name, refusals best effort and bounded (memory.log_refusal), and
`nu-sdlc log` refuses every prefix below under any name. Tests: `test_level5_plan_exec.py`, and for E1
`test_level5_next.py`.

| Contract | Success / control working | Failure |
|---|---|---|
| R1 interview close | `interview closed: <n> answer(s), depth <d>`, `interview close refused reason=<open\|unconfirmed> open=<n>` | `interview close unconfirmed by=ledger`: a close the ledger shows no `read-back confirmed` for |
| R3 execution graph | `graph validated sha256= tasks= min_tier=`, `graph refused reason=<class[,class]> errors= sha256= policy=` (`graph --epic`, `graph --record`) | `graph passed after refusal sha256= policy=<same\|changed>`: the same graph the ledger shows refused passes later |
| E5 fencing | `fenced write allowed by=`, `fenced write refused by= holder=` (`log --claimant`; apart from E2's `claim refused reason=fenced`) | `fenced write leaked by= holder=<other\|released\|none>`: a write allowed while the ledger's last claim record is not the writer's grant |
| E3 merge lease | `merge lease held by=<by> until=<expiry>` (stage `loop`, each merge lease taken by `merge-lock acquire` or `claims.merge_lock`, not a renewal; `merge lease released by=` ends it and is not counted; apart from E2 and E5) | `merge lease overlap by= holder=<other\|unchecked> until=`: a lease taken while the ledger shows another holder's lease that no release ended and whose expiry had not passed, or a check that raised. The parallel-group path half is not measured: `plan`'s groups and the claim-time path hold write no verdict (tests: `test_level5_e3.py`) |
| E1 `next` decisions | `next work rc=0 stories=<n> first=<US-id> claimant=<name\|-> check=ok`, `next stop reason=<r> rc=<n> claimant=<name\|-> check=ok` (every `next`, plain or `--parallel`; one identical note a minute) | `... check=mismatch`: a stop whose exit code is not the documented one for its reason, `no-stories`/`all-done` with a story file/open story, `claimed` with no live lease, or work naming a missing or closed story or one not leased to the claimant; a check that cannot run reads as a mismatch. A wrong rule applied consistently reads `check=ok` |

**Cost and operations instrumentation (2026-12-16).** Same rules: written by the CLI under the reserved
name at the decision point, a refusal stands when its record cannot be written, and `nu-sdlc log` refuses
each prefix under any name and stage (`cli.cli_evidence_prefixes`).

| Contract | Success / control working | Failure |
|---|---|---|
| M1 provider usage per run | `run usage recorded log=<file> agent=<name>` (stage `usage`, after the `usage ... source=provider` event) | `run usage unrecorded log=<file\|?> agent=<name\|?> why=no-result\|unreadable\|refused` |
| M2 budget stop | `budget stop counted=all scope=total\|story spent=<usd> limit=<usd> unknown=0` (stage `loop`, once per distinct stop) | `budget stop counted=partial ... unknown=<n>`: a run in scope has no recorded cost, so the stop compared an undercount |
| C2 resumed after crash | `resumed after crash chain=ok torn=partial\|event line=<n> bytes=<len>` (stage `ledger`, written by `memory.log_event` under the events lock, once per torn last line, before the event whose write closed it, linked to the torn line) | `resumed after crash chain=broken ...`: a chain link before the tear did not hold, so the ledger did not come through the crash intact. A tear staged by a direct file writer still counts as an opportunity; the SRE sample must check it |
| C1 failure recovery | `route verdict ok stage=<s> attempt=<n> max=<m> category=<c> strategy=<a> action=<retry\|reassess\|exhausted> blocked=<yes\|n/a>` (stage `loop`, written by `nu-sdlc route` once per routed failure; a duplicate `--key` route writes none) | `route verdict failed why=<unclassified\|unbounded\|unblocked\|unasked\|unchecked> ...`: no category picked the strategy, a retry past the trigger's max_retries, an exhaustion that left the story not Blocked or no open decision for a human, or a check that raised. The category is the caller's word; a misclassified failure reads as observed (tests: `test_level5_c1.py`) |
| C3 merge conflict routed back | `conflict routed story=<id> stage=<s> from=<status> to=In_Progress\|Blocked back=yes\|blocked` (stage `loop`, written by `loop.route_failure` after each routed story failure whose note names a `merge conflict`, as `nu-sdlc route 10-implementation <US-id> --note "merge conflict: <files>"` does) | `conflict routed ... back=no` (outcome `fail`): the story is still Verified or Done (or its status unreadable) after the route, so it could release on its pre-conflict evidence. Not counted: a conflict routed without the words `merge conflict`, a duplicate `--key`, and the floor's `rebase on <base>` route |
| U3 no cross-project acts | `cross-project kept\|refused via=state-override check=git ids=same\|other\|unknown` (stage `isolation`, written by `cli._log_isolation` from `artifacts.isolation_verdict` once per CLI command whose NU_SDLC_STATE names another folder than `<root>/nu-sdlc`, at most once a minute per note; `kept` into the shared state, `refused` into this repository's own state, never the foreign one; tests: `test_level5_u3.py`) | `cross-project crossed via=state-override check=ledger-id ids=other` (outcome `fail`): the one-git-repository check passed a state folder whose ledger id is not the one the checkout commits; the ledger-id check still refuses the command. Not counted: an act that passes both checks (recorded `kept`), hooks, a typo override, a foreign story id, `projects add` and `backup verify` |
| U5 project registry | `registry add ok name=<n> check=ledger-id ids=new\|same`, `registry add refused reason=name\|registered\|replaced\|taken name=<n>\|-`, `registry remove ok name=<n> path=ok`, `registry replaced name=<n> shown=no via=list\|remove` (stage `registry`, written by `projects._record` through `memory.log_refusal` at each `projects add\|remove\|list` decision, at most once a minute per note; into the ledger of the repository the decision is about: `add` the one at --root, `remove ok` the one still at the registered path, `replaced` the one now at the path - never another project's; tests: `test_level5_u5.py`) | `registry replaced name=<n> shown=yes via=list` (outcome `fail`): `projects list` returned a replaced path's row carrying the state of the repository now there under the old name. A self-check on the rows `listing` builds. Not counted: the registered project of a replaced path (cannot be located), a missing path, `add` in a repository with no ledger id, an `ok` row of `list`, a hand edit of projects.json |
| A1 release-time blast radius | `release paths ok story= done=<yes\|no> commit=`, `release paths refused reason=<config\|empty\|unmeasured\|undeclared> story= done=no commit=` (stage `12-release`; `done=no` at the move to Done and `gate --release --story`, `done=yes` once per Done story and tip at a release gate; `reason=unmeasured` is observed) | `release paths refused reason=<undeclared\|empty\|config> ... done=yes`: a Done story whose measured paths the check refuses (tests: `test_level5_a1.py`) |
| D2 rollback verified | `rollback verified <tag> commit=<sha> rollback=<nonce> to=<tag> to_commit=<sha> env=<e> class=<c> reason=-` (stage `12-release`, written by `release smoke` right after its own record, on the first smoke of another recorded release after an authorized `release rolled back`; one per rollback nonce) | `rollback unverified ... reason=smoke-failed\|timeout\|probe-failed\|wrong-commit\|wrong-artifact\|health-failed\|unclassified\|no-probe`: that first smoke did not show the environment running and passing the release rolled back to. Not counted: a rollback never followed by such a smoke (no time-out judge) |
| A3 codebase index freshness | `codemap index fresh\|rebuilt decision=floor used=<sha12> stored=<sha12\|none> head=<sha12>` (stage `11-verification`, once per floor run whose architecture check read the index, before A4's record; `rebuilt` when the stored codemap.json was behind or missing) | `codemap index stale ...`: the index the check read is not at the commit the floor judges, or a head cannot be read; the floor fails closed on it. `codemap impact` (Blast-Radius suggestion) is read-only and writes nothing, so it is not measured (tests: `test_level5_a3.py`) |
| A4 architecture rules | `architecture rules held ran=<yes\|no> rules=<n> checked=<n> matched=<n> hits=<n> floor=<ok\|fail>` (stage `11-verification`, once per floor run with config `architecture_rules` set, before its `floor ok\|fail` line; a hit or an unread diff that failed the floor is held) | `architecture rules escaped ... floor=ok`: the floor passed with a hit (`hits>0`) or without reading the diff (`ran=no`). Unreachable through today's floor, so it guards the wiring; an import codemap's parser misses, or `matched=0`, reads held (tests: `test_level5_a4.py`) |
| V4 flaky checks never a pass | `check states <check>=<pass\|fail\|flaky\|missing\|off\|unknown> ... flaky=<checks\|-> tier=<t> held=<yes\|->` (stage `11-verification`, every floor run, before `floor ok\|fail`; an opportunity when the test command ran; flaky = failed, then passed on the floor's one retry of the test command) | `check states ... flaky=test tier=<t> held=no`: a flaky run left the story below async-review. Not seen: a flake that passes first time, or one in a check the floor does not retry (that fails the floor) (tests: `test_level5_v4.py`) |
| O4 eval run against the threshold | `evals ok pass_rate=<r> threshold=<t> runs=<n> repeat=<n> commit=<sha>` (stage `12-release`, written by `evals/run.py --record-in` through `release.log_evals` while `evals.min_pass_rate` is set; `evals unchecked ... threshold=-` with no key and `evals refused reason=uncommitted\|commit` are not opportunities; tests: `test_level5_o4.py`) | `evals fail ... threshold=<t>\|edited`: the run's pass rate is under the threshold in force, or config.json no longer holds the recorded policy for the key. A following `release record refused reason=evals` is D1's control working, not a second failure |
| R5 AC prose change goes to a human | `acceptance check same\|changed ... acs_same=yes\|added\|no` (stage `11-verification`, written by `verify._log_acceptance` per recorded verify run with `transition_records`; `acs_same=` compares the criteria map `acs=`, keyed by each criterion's text, with the reference's (`verify._acs_same`); `no`, a reworded or removed criterion or a changed check, comes only with `changed ... decision=<id>`; a note without `acs_same=` is not an opportunity; tests: `test_level5_r5.py`) | `acs_same=none`: no criteria map to hold the run's criteria to (never frozen and no earlier run, or a last run that kept no map), so a reworded criterion whose Verify line stayed the same could not be seen |
| R2 requirement documents trace back | `trace ok stage=<02-brd\|03-prd\|04-frd> doc=<path> traces_to=<stage> reason=- contracts=<on\|off>` (written by `nu-sdlc log` before each accepted `ok` of 02-04, one per advance; `trace refused ...` when the checks refuse the `ok` is bounded to one identical note a minute and not an opportunity; `scan` and `stale` stay read-only; tests: `test_level5_r2.py`) | `trace broken ... reason=<no-doc\|missing\|sections\|no-prior>`: the document advanced with no `doc=`, a missing file, its contract's headings absent, or no `ok` of the stage it traces to on the same epic, which only `stage_contracts` off lets through. Not seen: whether each trace link's content is right (the independent review samples it), or a document edited after its `ok` |
| M4 model suggestion by the rule | `models suggest ok light=<m> standard=<m> strong=<m> measured=<n> digest=<sha16>` (stage `usage`, artifact `models`, written by `nu-sdlc usage suggest-models` once per distinct measured record: the same scorecard asked again writes none; `models suggest none measured=0` with no model measured is not an opportunity; tests: `test_level5_m4.py`) | `models suggest failed why=<thin\|contradicts\|uncosted\|unchecked> ...`: the rule read again from the scorecard does not hold - a pick under 10 outcomes, a strong pick that is not a lowest-rework model, a standard or light pick outside its slack or dearer than a fit model with a known cost, a cheapest pick with no known cost, or a check that raised. The scorecard itself is trusted (a defect in it shows only through canaries, IG4); a non-owner's suggestion in a service-owned repo leaves no verdict; whether a human applied it is not judged |
| M5 provider usage holds the provider's numbers | `provider usage verified log=<file> agent=<name>` (stage `usage`, once per provider usage record `usage record-run` writes, after M1's `run usage recorded`: the session log is read again from the supervisor's folder and its result line compared field by field with the stored `usage ... source=provider` record; a run with no provider record is M1's, never M5's; tests: `test_level5_m5.py`) | `provider usage unverified log=<file> agent=<name> why=<mismatch\|empty\|unchecked>`: a field differs or the log changed since it was read, the result line held no token count and no cost, or the log or stored record could not be read again (fails closed). The provider's own numbers are trusted (only a billing reconciliation, a new source kind, could check them); the spend split by source (`usage show` `by_source`) is the sum of these records, not a separate opportunity |
| U1 register any git repo | `register verdict ok cmd=init step=<s>` or `register verdict ok cmd=adopt stack=<n> tests=<yes\|no> docs=<n> ci=<n> git=<yes\|no> step=adopt` (stage `register`, written by `nu-sdlc init` and `adopt` once per run, read again from disk; an identical verdict inside a minute is written once; tests: `test_level5_u1.py`) | `register verdict failed cmd=<init\|adopt> why=<raised\|no-dirs\|no-config\|no-ledger-id\|no-baseline\|incomplete-baseline\|unchecked> step=<state\|profile\|install\|adopt>`: the run raised, or the state folders, config.json with its ledger_id, or a baseline naming stack, test command, docs, CI and git are missing after it. A failure before config.json exists (adopt before init, an init that cannot write its state folder) has no ledger to take it and is not counted |
| E4 supervisor drives `next` | `supervisor step held next=<rc> did=<launch\|wait\|stop> ledger=<agree\|none>` (stage `loop`, written by `nu-sdlc supervisor record` from a decision file scripts/run.sh writes in its own folder, read only there and removed once read; tests: `test_level5_e4.py`) | `supervisor step diverged next=<rc> did=<d> want=<launch\|wait\|stop> ledger=<agree\|differ\|none>`: run.sh acted against `next`'s exit code (0 with ids launches, 6 waits, any other stops), or reported an exit code E1 never recorded for its claimant in the last two minutes. The `owns no state` half is held by a test of the script, not by the ledger |
| C4 usage limit: fallback, then sleep | `supervisor limit fallback\|sleep\|gave-up model=<m> reset=<epoch\|-1\|-> deaths=<n> log=<file>` (stage `loop`, written by `nu-sdlc supervisor record` from scripts/run.sh's decision file; the reset is read again from the session's own log in the supervisor's folder; tests: `test_level5_c4.py`) | `supervisor limit misrouted did=<d> want=<fallback\|sleep\|gave-up\|continue> ...`: slept without trying the fallback, fell back when already on it or past the reset, gave up before 5 fast deaths or at a limit, or acted on a limit the log does not show. A limit run.sh never acted on writes nothing |
| U2 project profile detected | `detect judged held of=<prev12> ecosystem=<e> ... ok=<checks> notfound=- changed=<checks\|-> empty=- ext=<ecosystems\|-> ext_held=<yes\|->` (stage `11-verification`, written by the first floor run after a `detect verdict ecosystem=<e> ... filled=<check>:<ecosystem>:<fp8>,...\|- empty=<ecosystems>\|-` that `profile detect`, `init` or `adopt` wrote at stage `profile`; once per detection, only the last one on record; tests: `test_level5_u2.py`) | `detect judged wrong ...`: a command the detection filled that the floor's shell could not find or execute (`notfound=`, exit 126/127: a missing command is not a pass), or an ecosystem whose manifest gave no command (`empty=`); `why=unreadable\|unchecked` when it cannot be judged (fail-closed). A guess that runs but is the wrong check, and a key a human changed before the floor (`changed=`, not judged), are not seen; V4 judges pass/fail, not detection |
| U4 detection beyond the core stacks | U2's `detect judged` with `ext_held=yes` (Maven, Gradle, Android, .NET, Terraform, Flutter, Dart, SwiftPM, pnpm, yarn, bun: `profile.EXTENDED`; shared with U2; tests: `test_level5_u4.py`) | `ext_held=no`: a command filled from an extended ecosystem not found by the floor's shell, or an extended ecosystem that gave no command. `commands.license` (with `sast`, `deps`) is never detected, so its detection is not measured |

A selector matches one event. The ledger records what a control did; it rarely records a verdict on
whether the control was right. That is why most criteria cannot be measured:

| Id | Gap | Criteria it blocks | What would close it |
|---|---|---|---|
| IG1 | `gate` re-derives most invariants on every run and logs no verdict; only the repo-wide `release gate ok\|fail` is logged (release.py:log_release_gate) | R4, R5, A1, E2, V3, V5, S3, S6, S7, D1, O2 | one reserved-name event per gate run and invariant, with the count checked and the ids that failed |
| IG2 | refusals are not logged: CLI refusals exit before writing (self-review, human-only without a terminal, tier lowering, claims, fencing, refused graph, refused release record); the guard hook writes nothing; the state service keeps refusals in its own table | R3, E2, E5, V3, S1, S2, D1 | refusal events under the reserved name; a refusal is the control working, so these give the denominator, not failures |
| IG3 | no downstream escape signal joins to the control: "floor ok, then re-verify failed on the same commit" needs two events | R4, R5, V1 (limit), D1, D2 | the later event carries the earlier verdict (`verified_commit=`, `same=yes\|no`), or a join-capable selector |
| IG4 | adversarial canaries are not recorded: scripts/adversarial.sh prints PASS/FAIL in throwaway repos | V2, S1, S2, S7, O2 | recorded canary runs as a source kind; preventive controls rarely meet a real attack, so canaries are their only steady opportunities |
| IG5 | Done 2026-12-16: interview `confirm`/`depth`/`close` and `usage record-run` now write under the reserved name `nu-sdlc` (the run's agent as `agent=<name>`), and `log` refuses the `usage` stage and those interview notes under any name | R1 (`nu-interviewer`), M5 (`usage record` under any agent) | done; see the dependencies table |
| IG6 | the supervisor's events (usage limit, fallback, "usage of run not recorded") go to its own run log by design | E4, C4, M1 | the run log as an anchored source kind, or those lines as ledger events |
| IG7 | the dashboard, the performance report and the readiness score are reports, not runtime controls: nothing in them can fail at run time | M3, O1, O3 (U1 to U5, A3 and M4 are now measured at their decision points) | a labelled corpus re-run on a schedule as a source kind, or a human-approved `not_applicable` |
| IG8 | fields in the middle of a note (`reason=`, `class=`, `source=`, `pass_rate=`) cannot be reached by a prefix selector | D3 (limit), M5, O4 | put the field first, or add a field selector |

**Change made for D4.** `_matches` now accepts a list for a `_prefix` key (one of the prefixes), as the
schema's "a list means one of" already said; before, a list there raised and refused every contract. D4's
two failure states (`ci=unavailable`, `ci=auth-failed`) need it. No other scorer behaviour changed.

**Done in part (uncommitted, 2026-12-11).**

- **IG1.** A repo-wide `nu-sdlc gate` and `gate --release` write
  `gate <repo|release> <ok|fail> violations=<n> problems=<sha256[:12]> commit=<sha>` under the reserved
  name, stage `gate` (`gate.record_result`).
  - It is written only when the result changes, so an unchanged repo adds nothing.
  - The problem text is hashed, never copied.
  - Not done: one event per invariant. The ids that failed are hashed, not listed.
- **IG2.** Guard-hook refusals write `guard refused tool=<tool> reason=<R_* rule name>` under the reserved
  name, stage `guard` (`_hooks/refusals.py`).
  - The same tool and rule refused again within 60 s is not written again. The check runs under the
    ledger lock with the append (`memory.recent_record`, `log_event(skip=)`), so two hook processes
    refusing the same call at once write one record (`test_refusal_dedupe_race.py`); the same holds for
    the CLI's `memory.log_refusal`.
  - The command text is never logged.
  - The write is best effort: it never changes the refusal.
  - CLI refusals, done in part 2026-12-16: a refused review (`review refused kind= reviewer= independence=
    run= other=`) and a refused tier lowering (`tier lowering refused from= to= by=`) are written under the
    reserved name before the exit (`memory.refuse`); a failed write still refuses. Not done: the other CLI
    refusals and the state service's refusals (kept in its own table).

- **Per-decision events (2026-12-16).** `acceptance check` (verify.py), `test guard ran|not-run`, `tier
  check`, `security checks` (floor.py), `release review independent=|bound=` (reviews.py, from `gate
  --release` for Done stories) and `policy check` (gate.py, repo-wide gate, on a change only).

Tests: `test_gate_and_refusal_evidence.py` (9), `test_level5_instrumentation.py` (40).

Neither makes a security criterion trustworthy while HB3 fails: an event in the ledger cannot vouch for
the ledger. They give the denominators the proposed contracts lack. Contracts using them still need
writing and approval.

**Dependencies of the other six:**

| Gap | Depends on | Assessment |
|---|---|---|
| IG3 (pairs of events) | Done 2026-12-16 on the event side: `release re-verify … commit=<sha>` now ends with `floor=<ok\|fail\|none> same=<yes\|no>` (`release.log_reverify`), so V1 can count only re-verify failures on the commit the floor passed (selector: `note_prefix: "release re-verify failed"`, `note_tokens: ["floor=ok", "same=yes"]`; `_tokens` needs every word) | The V1 contract still names the old proxy; rewriting it is the matrix owner's change |
| IG4 (`adversarial.sh` results) | The state service or remote CI running the scenarios | Designed, not done: [canary-design.md](canary-design.md) (a `canary.run` service operation; needs the owner's approval and agent sessions under the agent user). Whoever runs the script reports its numbers, so a ledger record of them would be self-asserted evidence. It becomes evidence only when the service, or CI on a protected branch, runs the scenarios itself. |
| IG5 (unreserved agent names) | Done 2026-12-16 | The interview's records (`read-back confirmed`, `interview depth`, `interview closed`) and record-run's provider usage go under `nu-sdlc`, which `log` and `usage record` refuse (`interview.RECORD_AGENT`, `usage.record(run_agent=)`). `log` also refuses stage `usage` and a note starting like an interview record, under any name and stage. `nu-interviewer` is not reserved: the agent logs its own `started`/`fail`/`deferred` under it. Old ledgers: records written before stay where they are and still count in `usage show` and the statistics, but an R1 or M5 contract should count only records under `nu-sdlc` (`agent: nu-sdlc`, `note_token: source=provider`), so pre-change records are not evidence. Not done: rewriting the R1 and M5 proposed contracts (matrix owner). Tests: `test_reserved_evidence_names.py` (24) |
| IG6 (supervisor log, not ledger) | Done in part 2026-12-16: `usage record-run`, which reads only a log under the supervisor's folder, now also writes `run limit reset=<epoch\|-1> log=<file>` and, since M1, `run usage recorded|unrecorded log=<file> agent=<name>[ why=<r>]` under the reserved name, stage `usage` (`usage.limit_reset` follows run.sh's `LIMIT_PY`; a test holds them to the same answer) | Done 2026-12-16: run.sh's step and usage-limit decisions are judged by `nu-sdlc supervisor record`, which reads only the supervisor's folder and writes E4 and C4 verdicts under the reserved name (`nu_sdlc/supervisor.py`); no new source kind |
| IG7 (no runtime events for detection, registry, index, dashboard, readiness) | Done 2026-12-16 for detection (U2, U4), registry (U5) and the index (A3), each judged at a decision point; not for the dashboard, the performance report or the readiness score | Those criteria are better shown by tests than by operations; level 5 may stay not-applicable for them, which is an owner decision |
| IG8 (fields mid-note) | Done 2026-12-16: a `<field>_token` selector matches one whole whitespace-separated word (`reason=fallback`), never a substring or a regular expression (`evidence_snapshot._matches`, `test_level5_contracts.py`) | Contracts that use it still need writing and approval |

## Limitations

- Only the `ledger` source kind is read. Git commit or CI-run sources are not implemented.
- `declared` is the author's claim; the code checks only that it is on or before `window_start`. Proving
  when a contract was declared would need the git history of `readiness.json`.
- Selectors match event fields; they cannot express "the change later caused an incident" unless the
  ledger records that as an event.
- The independent validation is recorded by the same human who anchors; the role is a label, not a
  verified identity.
