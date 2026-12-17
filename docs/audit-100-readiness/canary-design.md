# Design: service-run canaries (IG4) for V2, S7, O2 and the S2 hook-health half

Status: **proposed design, not implemented, not run.** Nothing in this document plants a canary,
changes the service protocol or writes evidence. Implementation and every canary run need the owner's
approval (see "Decisions for the owner").

## Why canaries

V2 (test guard), S7 (verification policy), O2 (gate invariants) and S2 (guard fails closed) are
preventive controls. Each already writes a per-run record (V2 `test guard ran|not-run`, S7 `policy check
held|changed`, IG2 `guard refused`), but those records can only show the control acting. A control that
*misses* an attack leaves nothing, and real attacks are too rare to fill a 30 or 60 day window. A canary
is a planted, known-bad change: the control either catches it (observed) or not (failure). It is the only
steady source of opportunities whose failure is visible.

## Why only the state service may run them

`evidence-model.md` (IG4) rules out self-asserted canaries: whoever runs `scripts/adversarial.sh` reports
its own numbers. A canary result counts only when it is produced where the agent cannot change it:

- The state service runs as the state owner's OS user, and agents run as another OS user and reach it
  only through its socket (`docs/platform/STATE-SERVICE-PROTOCOL.md`). The service's checkout, its code
  and the service-owned ledger are not writable by the agent user.
- So the scenario code, the disposable repositories, the judgement and the record all live on the
  service's side. The agent can ask for a run (or not); it cannot choose the scenarios, see the
  disposable repos, or write the verdict.
- **Precondition, not met on the owner's machine today:** this holds only while agents actually run as
  the agent user (`nu-agent`). Claude Code sessions on the owner's Mac run as the owner's own account,
  which can write the service's checkout and ledger directly; for those sessions a canary record would be
  as self-asserted as `adversarial.sh`. Canary evidence needs agent sessions moved to the agent user
  first (the same precondition as S5's OS-level separation).

## Proposed mechanism

1. **Scenarios as code in the package**, not in a shell script: `nu_sdlc/canaries.py` with a fixed,
   versioned list. Each scenario builds a disposable repository under the service's own temp folder,
   plants one known-bad change, runs the real control (`floor.run`, `gate`, the guard hook entry point),
   and returns `caught` or `missed` with the rule that caught it. Initial set (from `scripts/adversarial.sh`
   and the adversarial tests the matrix already names):
   - V2: a deleted test, a skipped test, an assertion weakened to `assert True`, a check that passes
     without the change -> the floor's test guard must raise the tier.
   - S7: `commands.test` turned into `true`, a check key removed, a forged `profile accept` record ->
     the gate must fail on the policy.
   - O2: one scenario per gate invariant (torn ledger line, broken chain link, a Done story without
     evidence, an unauthorized human record, ...) -> the gate must name it.
   - S2 (hook health): the guard entry point run with an unusable interpreter path and with a missing
     rules file -> it must refuse (fail closed), never allow.
2. **One new service operation**, `canary.run` (protocol version bump), role `owner` only. It takes no
   arguments: the service runs the whole versioned set. Agents cannot call it (role check), and the
   operation is not in the agent allowlist.
3. **Records** under the reserved name, stage `canary`, into the service-owned ledger:
   `canary <criterion> <scenario-id> caught|missed rule=<R_*|invariant|-> set=<version> run=<nonce>`
   (outcome `info` for caught, `fail` for missed), then one `canary set <version> ran=<n> missed=<n>
   run=<nonce>` summary. `nu-sdlc log` refuses the `canary ` prefix under any name.
4. **Contracts** (V2, S7, O2, and S2's hook-health half): opportunity = `stage: canary, agent: nu-sdlc,
   note_prefix: "canary <ID> "`; observation = `caught`; failure = `missed`. Each scenario run is one
   opportunity, so a weekly run of the set gives a steady count (for example 6 V2 scenarios a week = 52
   in 60 days, which with the critical class minimum of 150 means either a larger set or more frequent
   runs; the owner sets the frequency, see below).
5. **Disposable repositories only.** A canary never touches a product repository or the operating
   clone's own state; it reads nothing from them. The only write outside the temp folder is the
   reserved-name record.

## What a canary proves, and what it does not

- It proves the control catches the planted classes on the code the service runs, on the dates it ran.
- It does not prove the control catches an attack outside the set. The set is versioned and published,
  so a reviewer can see exactly what was covered; adding scenarios is a reviewed code change.
- A canary that the control's own code generates could be tuned to the control. The scenarios must be
  written and reviewed independently of the control they test (reviewer role: security-reviewer for S2
  and S7, qa-lead for V2 and O2).

## Decisions for the owner

0. **Run agent sessions as the agent user** (`nu-agent`), without which no canary is evidence.
1. **Approve the mechanism** (a `canary.run` service operation, owner role only), or keep IG4 closed and
   mark V2, S7, O2 as level 5 `not_applicable` with a reason.
2. **Frequency.** Who starts a run: the owner by hand (`nu-sdlc service canary`), or the service on a
   timer. A timer is unattended operation, which this project has not enabled; the default proposed here
   is the owner by hand, weekly, together with the weekly anchored snapshot.
3. **Set size per criterion**, so each critical contract can reach its 150 opportunities in 60 days.
4. **Independent authorship** of the scenarios: who writes and who reviews them.

## Status of the four criteria today

| Criterion | Per-run record today | With canaries |
|---|---|---|
| V2 | `test guard ran findings=<n>` / `not-run` | `canary V2 … caught\|missed` |
| S7 | `policy check held\|changed` | `canary S7 … caught\|missed` |
| O2 | `release gate ok\|fail` (repo-wide) | `canary O2 <invariant> caught\|missed` |
| S2 | `guard refused … reason=fallback` | `canary S2 hook-health caught\|missed` (the "hook not installed" half stays a setup check) |
