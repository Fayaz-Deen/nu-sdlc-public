# nu-sdlc: architecture and review brief (2026-12-16)

Supersedes `CHATGPT-REVIEW-BRIEF.md` (2026-12-11). Written to be read on its own: the repository
(`github.com/Fayaz-Deen/nu-sdlc`) is private, so the reviewer may only have this file and the files
attached with it.

---

## 0. Instructions for the reviewer

You are an independent, adversarial reviewer. One AI model designed, wrote, tested and reviewed this
system, so its own review is not independent. Please:

1. Judge whether the **architecture decisions** in section 4 are sound for the stated goal, and name
   the ones you would reverse.
2. Look for ways an agent can make false delivery state look true (sections 5 and 6).
3. Rank every finding **critical / high / medium / low**, each with a concrete failure scenario and a
   fix. Say "no finding" when you find none; do not pad.
4. Separate what you verified from the material attached from what you infer.

---

## 1. What nu-sdlc is, in one paragraph

nu-sdlc is a software-delivery lifecycle for **AI coding agents** (Claude Code today). A human types
one line, for example `/nu-sdlc start "User authentication via OAuth"`. 42 specialised Claude Code
subagents then interview the human, write the BRD, PRD and FRD, set an autonomy tier, cut stories,
implement them, verify them and release them through 14 stages. The core idea is a strict split:
**agents write prose and code; a deterministic CLI decides every piece of state; humans sign only
what matters.** No agent may write a story id, a `Status:`, a `Verified:` or an `Operator-Signoff:`
line. The CLI writes them, from evidence it checks itself.

It is a Layer-1 "how agents work" repository. It contains no product code. Product repositories
install it (`nu-sdlc init`) and keep their own delivery state in `<repo>/nu-sdlc/`.

---

## 2. The parts

| Part | Where | What it is |
|---|---|---|
| **State core (CLI)** | `nu_sdlc/` (~15,500 lines, Python 3.10+, stdlib only, zero runtime dependencies) | Ids, status transitions with invariants, acceptance-criteria execution, tiers, decisions, reviews, the gate, the ledger, the loop. Run as `python3 -m nu_sdlc` / `nu-sdlc`. |
| **Agents** | `agents/nu-*.md` (42 files) | Claude Code subagents with YAML frontmatter (`name`, `tools`, `skills`, `model`, `maxTurns`). Each names its stage, inputs, outputs and the CLI commands it runs. |
| **Orchestration skill** | `skills/enterprise-skills/nu-sdlc-workflow/` (`SKILL.md` + 22 stage prompts) | The main Claude Code session acts as orchestrator only: it starts agents, runs CLI commands, talks to the human. It writes no document or code itself. |
| **Knowledge skills** | `skills/enterprise-skills/nu-skill-*/` (43) | One topic each: INVEST, EARS, STRIDE, testing pyramid, SemVer, SLO/SLI and so on, loaded by phase. |
| **Stage registry** | `agents/_contracts/stage-registry.json` | Single source of truth: stage → owning agent, permitted specialists (`specialist_routing`), who is re-invoked on failure (`triggers.on_fail`). |
| **Seats** | `seats/` | Five roles: Engineering, QA, Product (build); Architect, Security (consult). A seat never reviews its own work. |
| **Context** | `business-context/`, `architecture-principles/`, `AGENTS.md` | Per-engagement business rules (1 page max each), normative engineering principles (half page max each), nine operating rules. |
| **Hooks** | `nu_sdlc/hooks.py`, `nu_sdlc/_hooks/` → product repo `.claude/settings.json` | `SessionStart` injects `nu-sdlc status`; `PreToolUse` blocks hand-written state, edits of CLI-owned files, pushes/merges, human-only commands; `SessionEnd` closes the session event. |
| **Ledger** | `<repo>/nu-sdlc/.ledger/events.jsonl` | Append-only JSONL. Each event carries `prev`, the sha256 of the previous line; the chain starts from a per-project `ledger_id`. |
| **State service** | `nu_sdlc/service.py`, `acl.py`, `inflight.py`, `service_client.py` | Optional. State owned by the owner's OS user; agents run as a separate user `nu-agent` and ask the service to act. |
| **Readiness scorer** | `scripts/readiness.py`, `scripts/readiness_v2.py`, `docs/platform/readiness.json` | 48 criteria in 10 dimensions, levels 0–5, 8 hard blockers, per-scope qualification gates. |
| **Evals** | `evals/` | Live agent runs against a sample app. Run by hand, never in CI (they cost money). |

---

## 3. How work flows

### 3.1 The pipeline

| Phase | Stages | Runs | Owner(s) |
|---|---|---|---|
| 0 Adopt | 00 | Once, for an existing codebase | `nu-sdlc adopt` (baseline, in-flight stories from unmerged branches) |
| 1 Planning & Requirements | 01 Clarify → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | Once per request | `nu-interviewer`, `nu-prd-creator`, `nu-architect` (+ security architect, compliance, tech lead, PM, estimator) |
| 2 Design | 07 (only for stories with a UI surface) | Per story | UX researcher, UI designer, accessibility |
| 3 Development | 08 Dependencies → 09 Planning → 10 Implementation | Per story | `nu-architect`, `nu-tech-lead`, `nu-developer` (routes to ~15 specialist engineers) |
| 4 Testing & Security | 11 Verification | Per story | `nu-qa-reviewer` coordinating `nu-code-reviewer` and specialists |
| 5 Release | 12 Release | Per story | `nu-release-agent`, `nu-integrator` |
| 6 Operations | 13 Observe | On demand | SRE, SecOps, FinOps, incident commander |

Stage 01 is a real interview: one question per message, 8 areas, at most 40 answers, a read-back
the human confirms. Stage 02 cannot start until `nu-sdlc interview status <EP>` prints `closed`.

Side lanes: `quick` (≤4 questions, ≤3 stories, skips 02–06/08/09, tier never below async-review),
`hotfix` (enters at Stage 10, security review every time), `discover` (market/estimate, ends in a
human decision), `maintain` (one dependency-upgrade story per group), `run --parallel N` (one git
worktree per story, local serial merges by `nu-integrator`, nobody pushes).

### 3.2 Every state change is a CLI call

Examples: `new story … --tier --ac --verify "shell <cmd>"`, `transition US-… Ready` (refused without
a `Verify:` line per criterion and, at async-review or above, a security review on record),
`branch start`, `verify floor`, `verify run`, `review request` then `new review`, `gate --release`,
`transition US-… Done` (refused until the verified commit is in the base branch or the PR is seen
merged). A failing stage calls `nu-sdlc route`, which decides retry, reassess or block, with bounded
retries and model escalation, then a deferred decision for a human.

### 3.3 Autonomy tiers

| Tier | Ships when |
|---|---|
| `autonomous` | Acceptance criteria pass on the commit. No human. |
| `async-review` | Plus an independent code review (a seat other than the author's, stamped for the current commit). |
| `hard-gate` | Plus a human `Operator-Signoff:` written by `nu-sdlc signoff` (passphrase or Touch ID). |

Tier is set by the Architect seat and may only tighten. Auth, payments, PII or a shared contract is
never `autonomous`. The CLI raises tiers itself: a Verify line that already passes on the start commit
(it tests nothing new), fewer assertions, a flaky test, a secret, or a sensitive path.

### 3.4 What a human does

Answer the interview; answer deferred decisions in batch (`decision list` / `resolve`); mark manual
acceptance criteria (`verify mark`); sign hard-gate stories (`signoff`); pause/resume; accept policy
changes (`profile set` / `profile accept`); record a release (`release record`). Every one of these
asks for the enrolled human's passphrase at a terminal the CLI opens, and refuses a process with
`CLAUDECODE=1`. `nu-decision-maker` may answer a deferred decision only with a written basis the CLI
checks (a human-confirmed interview answer, or a committed context file identical to the base branch).

---

## 4. Architecture decisions

Each row: the decision, why, what was rejected, and the cost we accepted. Please challenge these.

| # | Decision | Why | Rejected alternative | Accepted cost |
|---|---|---|---|---|
| AD1 | **State is decided by deterministic code, never by the model.** Agents call the CLI; the CLI writes every id and state line. | LLMs hallucinate progress. A state line an agent typed is a claim; one the CLI wrote after running the check is evidence. | Agents maintain status in markdown/tracker fields. | Every action needs a CLI verb; prompts must name exact commands (`validate.sh` checks prompts only name verbs that exist). |
| AD2 | **No daemon / no orchestrator process.** Autonomy comes from the ledger, hooks, gate checks and a loop whose decisions (`next`, `route`) the CLI makes; Claude Code is the executor. | Nothing to keep running or secure; survives session loss. An earlier SDK-based orchestrator (`google.antigravity`) was found never to have run and was removed. | A long-running orchestrator service. | Depends on Claude Code features (subagents, hooks). Other runtimes need adapters (not built). |
| AD3 | **Python 3.10+, standard library only, zero runtime dependencies** (`AGENTS.md` rule 8; a dependency needs a decision record). | Small trusted base; the gate and hooks must run in any repo's environment; supply-chain surface ~0. | Click, pydantic, a DB. | Hand-written parsing, locking (`fcntl`, POSIX only — no Windows). |
| AD4 | **Packaging with `pyproject.toml`, editable install, `NU_SDLC_ASSETS` env var** (`agents/_docs/decision-0001-packaging.md`). | Hooks run `python3 -m nu_sdlc` in subprocesses where `PYTHONPATH` is absent; a hook that cannot import used to fail open. | `PYTHONPATH` only. | The hooks use whichever `python3` is first on PATH (on macOS often Apple's 3.9: a documented hazard). |
| AD5 | **File-based state in the product repo** (`epics/`, `stories/`, `reviews/` markdown + `config.json` + `INDEX.md` + `decisions.jsonl` + ledger). | Diffable, reviewable in PRs, no server, works offline. | A database or a hosted tracker as source of truth. | Any process of the same OS user can write the files; integrity comes from detection, not prevention (AD7–AD9). |
| AD6 | **Hash-chained, append-only ledger with a per-project genesis** (`ledger_id`). | Detects an edited, deleted, inserted or reordered line; a per-project genesis stops replaying events from another project (a real defect, fixed). | Plain log; signed log. | The chain is unkeyed: a correctly linked appended line, or a full rewrite, is not detected by the chain alone. |
| AD7 | **Re-derive, don't trust.** The gate re-checks each status against the `transition` record, Done against branch + floor pass + merge, reviews against the commit, `gate --release` re-runs every Verify line and the project's test command on the tip. | Records can be forged; recomputation cannot. | Trust recorded results. | Things that cannot be recomputed (who reviewed, that an agent ran) stay records; tests that pass but test too little still pass. |
| AD8 | **Human authority = a passphrase-derived key (PBKDF2) and an HMAC per human-only action**, over action, scope, name, nonce, time and the prior ledger hash; `human audit` recomputes them; optional Touch ID via a small Swift keychain helper that never outputs the key. | Gives a secret the agent does not have, so a forged authorization is detectable. | OS accounts per human; hardware tokens. | Same-user agent can trigger the Touch ID prompt; first enrollment before any human is a known speed bump (work is refused until a human enrolls). |
| AD9 | **Policy (`config.json`) is held to the policy on record.** `init` records a baseline; human-only `profile set` / `profile accept` record changes; the gate fails any other edit. | An agent that edits `commands.test` to `true` would switch the floor off. | Trust the file. | See section 7: today's fix for keys `detect` fills after `init`. |
| AD10 | **Hooks are a seatbelt, not a boundary.** `PreToolUse` blocks known routes; when the guard cannot run it fails closed for protected actions; an allow counts only with a one-time token. | Cheap prevention of the common mistakes; honest about what it is. | Chasing every script route in the guard (rejected: unbounded). | A Python script that names no protected path passes the guard. |
| AD11 | **Trust boundary options A / B / C** (`docs/adaptive-orchestration/security-hardening/03-TRUST-BOUNDARY-DECISION.md`). A = same OS user, supervised; B = separate OS user for agents + a state service owned by the owner; C = protected branches on the git host. Recommendation: A + C for supervised use; B + C for unattended. | Under one OS user every local record, even `RELEASED`, can be scripted. Only a different UID or a remote check changes that. | Pretending the hook is a boundary. | B is built (state service, `nu-agent` uid 401, peer-UID auth) but is machine setup the owner must run; on the private repo C needs a paid plan. |
| AD12 | **State service (Option B) authenticates by kernel peer UID**, ~30 allowlisted operations with per-argument validation, no append/write/exec operation, human-only verbs refused, persisted request ids, increasing per-session sequence numbers, expiring sessions; agent programs run via `sudo -n -H -u nu-agent --`. | Makes "the agent cannot write state" true by OS permissions, not by convention. | Container sandbox; a remote service. | Agents sharing one `nu-agent` UID cannot be told apart; no protection against root or the owner account. |
| AD13 | **Verify floor on the exact commit**, with blast-radius enforcement (changed paths must be inside the story's `Blast-Radius`), security commands (`sast`, `deps`) required from async-review, secret scan, test-weakening guard. | "Tests pass" must mean on this commit, for this change, with these checks. | CI-only verification. | Requires a clean working tree; slower loops. |
| AD14 | **Independent review is enforced by seat, not by name**: author seats come from the ledger's Stage 10 work; with `reviewer_runs` the reviewer must be an agent run the Agent-tool hook recorded after the request. | A model reviewing its own diff is not review. | A typed reviewer name. | The hook runs as the agents' user: it proves a run started, not that it read the diff. |
| AD15 | **Defer, don't guess.** A judgment call becomes `decision defer`; work on everything else continues; humans answer in batch. An order of authority (security rules > human decisions > business context > principles > repo > evidence > specialist advice > safe reversible choice > defer). | Prevents invented retention periods, tenancy defaults, business rules. | Agents decide and note it. | More human touchpoints; a queue to manage. |
| AD16 | **Readiness is scored by tests, not by claims.** Level 4 needs named adversarial tests passing; level 5 needs a pre-registered evidence contract met by a snapshot recomputed from ledgers and anchored outside the repo; qualification needs a human-approved sha256 digest over the matrix, thresholds, test files, fixtures and the scorer (any edit voids it). | Stops the author from grading itself up. | A checklist score. | No criterion is at level 5 yet (needs weeks of real operation). |
| AD17 | **42 specialised agents** routed by a registry, rather than a few generalists. | Narrow prompts, narrow tool grants (`scan` checks grants cover declared outputs). | ~8 generalist agents. | Large surface; ~14 agents never run live; consolidation waits on eval data. |

---

## 5. Trust model in plain terms

- **Same-user deployment (default):** the CLI's checks prevent mistakes made *through the CLI*; the
  hook deters direct routes; the ledger chain and the gate *detect* inconsistent or edited records;
  `gate --release` *recomputes*. A script that writes a fully consistent history can reach
  `RELEASE_READY`; a test (`test_forgery_boundary.py`) shows it. A forged `RELEASED` is caught only by
  a full `nu-sdlc human audit`, and only if the agent never modified the installed CLI before the human
  typed the passphrase. The README says this plainly: supervised delivery, not unattended.
- **Separated deployment (state service + `nu-agent`):** the agent cannot write state, ledger, store,
  CLI or guard. 20 cross-UID attacks plus the HB3 test pass against a real second user on the owner's
  Mac (forged linked events by 9 file routes, shadow state, edited CLI copy, human impersonation,
  session reuse, replay, transition bypass, forged release completion).
- **Host protection:** rulesets/branch protection make the shared `main` require PR + checks.
  Live evidence exists on a public scratch repo; the private repo has no server-side protection
  (plan limit).

---

## 6. Current state (facts with dates)

- **Code:** `main` last merged 2026-12-12 (`66b84fa`), ~220 commits. Full suite on `33ef58b`:
  3,141 passed / 0 failed / 1 skipped / 3 xfailed on macOS arm64 with Python 3.10, 3.11, 3.12 and 3.13,
  cross-UID tests included. Linux 3.10 and 3.13 in Docker ran too (`RUNTIME-PLATFORM-EVIDENCE.md`).
- **Readiness (scripts/readiness.py at `ae3bb00`):** 80.0 / 100, 241 named tests pass, all 8 hard
  blockers hold. Core-SDLC and security-enforcement were NOT QUALIFIED on governance (and the latter
  also on the "agent runs as the state owner on this machine" deployment gate); the owner then
  recorded the governance approval (`66b84fa`). Runtime/platform scope: not assessed. No criterion at
  level 5.
- **Branch under work today:** `fix/policy-baseline-detected-keys` (see section 7).

---

## 7. Change under review today (2026-12-16)

**Problem.** A fresh clone of a repository failed `nu-sdlc gate` with "config.json is not the policy
nu-sdlc last recorded (added: base_branch, integration)". Cause: `detect` fills `base_branch`,
`integration` and `commands.*` from the repo (its git remote, default branch, manifests). Those keys
were accepted only while the clone *detected the same values*; a clone with a non-GitHub remote did
not, so it failed.

**Fix in two steps.**

1. (committed, `4e61b54`) `init` records the policy baseline **after** detection, inside `finally`
   so a crash still leaves a baseline.
2. (uncommitted, reviewed here) keys that `detect` fills **later** (`adopt`, `profile detect`) are
   recorded too: `detect` appends a ledger event `profile detect added=<key:fp,…>` written as the
   CLI's reserved agent name. The policy on record = the last baseline/`set`/`accept` plus later
   detect records, which may **add** keys but never change one. `nu-sdlc log` refuses such a note,
   and a detect record by any other agent counts for nothing. Only keys `detect` filled in that call
   are recorded, so a hand edit made before it stays a violation.

**Tests:** clone after later detection passes; a later-detected key edited or removed fails; a hand
edit is not laundered by `detect`; a forged detect record is refused or ignored. One existing test
expectation changed on purpose (removing a detected `commands.test` now also fails the gate).

**Internal adversarial review (same day) found and fixed one regression.** As first written, the gate
trusted any detect record under the CLI's agent name. A detect record carries no secret, so a same-user
script could append one, correctly chained, for any new key (for example `sensitive_paths: []`), and the
gate passed. Before the change such a key needed a human-signed `profile set` / `profile accept`. Fix:
a detect record counts only for a key `detect` fills (`base_branch`, `integration`,
`commands.test|lint|format|typecheck|build`) and a value it could have written in this checkout (the
command detected today, `integration: pr`, a base branch detected today or an existing
`main`/`master`/`develop`). A detect record for any other key, under another agent name, or malformed
fails the gate. Regression tests in `nu_sdlc/tests/test_policy_clone.py`.

**Review questions for this change.**

- The detect record carries no secret (like the baseline, transitions and floor passes). Under the
  same OS user a script can append one with a valid chain link. With the key/value validation, is
  what remains (a detectable key set to a value `detect` could produce here, e.g. `base_branch:
  develop` where `develop` exists) within what the gate accepted before?
- Is recording repo-derived values (e.g. `commands.test = make test` from a Makefile the agent
  controls) as policy a weakening? Before this change the same value was accepted as long as the
  repo still showed it.

---

## 8. Known limits (challenge them)

1. One OS user per concurrent agent is needed to tell agent sessions apart; sharing `nu-agent` means
   tokens scope requests but do not authenticate a process.
2. Nothing protects against root or the owner's own account.
3. Ledger integrity is not correctness: agent-written checks can be weak; the floor's weakening guards,
   review, hard-gate sign-off and evals are the controls.
4. Hooks use whichever `python3` is first on PATH (Apple 3.9 on the owner's Mac is below support).
5. Only Claude Code on macOS has been run live. Codex, Gemini, Hermes, Windows: unsupported.
6. Tests write guard-refusal events into the checkout's own ledger (a test isolation bug, open).
7. Level-5 evidence needs weeks of real operation; instrumentation for 15 more criteria is not built.
8. One AI model wrote, tested and reviewed all of it.

---

## 9. Questions for you

1. Are AD1–AD17 the right decisions for "autonomous delivery with humans signing what matters"?
   Which would you reverse, and what would you do instead?
2. Is the file-based state plus hash-chained ledger (AD5, AD6) a sound base, or should the source of
   truth move behind the state service by default?
3. Can an agent make the gate accept forged completion in either deployment? Give a path.
4. Is the human authorization design (AD8) sound, including Touch ID and the ok/bad-only audit?
5. Is 42 agents justified, or is it complexity without evidence?
6. What is the single highest-risk gap, and what must be true before this runs unattended?

## 10. Files to attach, in order of value

`AGENTS.md`, `CLAUDE.md`, `README.md` (sections "How it works", "Architecture", "Trust boundary"),
`docs/adaptive-orchestration/security-hardening/03-TRUST-BOUNDARY-DECISION.md`,
`docs/platform/STATE-SERVICE-PROTOCOL.md`, `docs/audit-100-readiness/threat-model.md`,
`nu_sdlc/gate.py`, `nu_sdlc/floor.py`, `nu_sdlc/memory.py`, `nu_sdlc/human.py`, `nu_sdlc/profile.py`,
`nu_sdlc/service.py`, `nu_sdlc/_hooks/block_handwritten_state.py`, `agents/_contracts/stage-registry.json`,
`docs/platform/readiness.json`, `agents/_docs/decision-0001-packaging.md`.
