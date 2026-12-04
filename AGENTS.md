# AGENTS.md - operating rules for agents in nu-sdlc

1. State is decided by `python3 -m nu_sdlc`. Never hand-write an id, a `Status:`, a `Verified:` line,
   or an `Operator-Signoff:` line. `nu-sdlc gate` runs before every commit and catches all of them.
   A manual criterion counts only when a human marked it with `nu-sdlc verify mark`; a hand-written
   manual line fails the gate. Every human-only command asks for the enrolled human's passphrase at a
   terminal, and the gate fails a human-only record that cites no such authorization. An agent never
   has the passphrase: it defers and goes on.
2. Every story carries `> **Tier:** autonomous | async-review | hard-gate`, set by the Architect seat
   (`seats/architect.md`). Tier only tightens.
3. Async-review or above, or anything touching auth / payments / PII / a shared contract: the Security
   seat (`seats/security.md`) reviews before the plan is accepted. The record is a ledger event: after
   `nu-security-architect` returns (it has no Bash), the orchestrator runs `nu-sdlc log <stage>
   nu-security-architect <EP-id or US-id> ok`; at Stage 09 `nu-architect` runs it, because it moves the
   story to Ready itself. With `security_review_required` in `config.json` (on in a new repo), the move
   to Ready is refused without that event.
4. Ground the PRD in `business-context/<product>.md`; cite `architecture-principles/*.md` in plan
   rationale. Never invent a retention period, a tenancy default or a business rule.
5. A judgment call is deferred with `nu-sdlc decision defer`, never guessed. Work continues on everything
   else. `nu-decision-maker` may then answer it with `nu-sdlc decision decide`, only with a basis the CLI
   accepts: an interview answer only when a human confirmed the read-back with the passphrase, a
   context file only when it is committed and the same as in the base branch. Everything else waits for
   a human, who answers in batch with `nu-sdlc decision list` / `resolve` (passphrase at a terminal).
6. A seat never reviews its own work. Reviews are `nu-sdlc new review`; `--author` and `--reviewer` name
   a seat or an agent of a seat, and independence is judged by seat. Done needs an independent review
   with `Verdict: pass`, and the latest independent review must not be a fail. A sign-off review does
   not count as the independent review.
7. Release is `nu-sdlc gate --release`. A hard-gate story ships only with a human-written
   `Operator-Signoff: <name> <date>` line in a review. Agents never write that line.
   The human writes it with `nu-sdlc signoff`, which asks for the passphrase at a terminal.
8. Python 3.10+ and nothing else for `nu-sdlc`. No dependencies are added to it without a decision record.
9. A story is released only when `nu-sdlc verify floor` passed on its current commit, its evidence is
   for that commit and the paths it changed are inside its `Blast-Radius`. A commit made after the
   floor ran needs the floor again; `nu-sdlc gate --release --story` checks it on the story's branch.
   A story is Done only once it is merged: in the base branch (`integration: local`) or seen merged by
   `nu-sdlc pr sync` (`integration: pr`).

## Order of authority

When a decision has more than one possible source, the higher one wins:

1. Security and governance rules (`AGENTS.md`, the tier, the gate).
2. A decision a human already made.
3. The engagement's `business-context/` file.
4. `architecture-principles/`.
5. What the repository already does.
6. Evidence from a command that was run.
7. A specialist agent's advice.
8. A safe, reversible technical choice, recorded with its reason.
9. Otherwise: a deferred decision for a human.

An agent's advice never overrides 1 to 4. When nothing in 1 to 8 answers the question, defer it.
