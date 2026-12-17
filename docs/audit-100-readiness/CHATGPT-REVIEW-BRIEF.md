# nu-sdlc: independent review brief (2026-12-11)

> Superseded by `CHATGPT-REVIEW-BRIEF-2026-12-16.md`, which adds the architecture decisions and the
> current state. Kept as the record of the 2026-12-11 review request.

You are asked to review a security- and evidence-critical system as an outside reviewer. Be adversarial:
the code and its tests were written and reviewed by one AI model, so its own review is not independent.
Report findings ranked critical, high, medium or low, each with the failure scenario and a fix.

## What nu-sdlc is

nu-sdlc is a stdlib-only Python CLI that decides the delivery state of software work done by AI coding
agents (Claude Code today). It is built from:

- a hash-chained ledger (`nu-sdlc/.ledger/events.jsonl`; each line names the sha256 of the line before);
- a verify floor, which runs each story's acceptance checks on the exact commit;
- an independent review by another agent;
- a release gate;
- three tiers: autonomous, async-review, hard-gate;
- human-only actions, authorized with a passphrase (now optionally Touch ID).

Agents do the work; the CLI decides what is true. A story moves through 14 stages (01 Clarify to
13 Observe). Implementation (Stage 10) and verification (Stage 11) loop: a failure routes the story back,
with bounded retries and model escalation, then blocks for a human.

## Current state (on `main` at 1b1db88, measured on the owner's Mac)

- **Readiness score: 80.0 / 100.**
  - 48 criteria in 10 dimensions, levels 0 to 5. All 48 are at level 4: named tests and named adversarial
    tests pass. No criterion is at level 5 (sustained, evidenced operation).
  - The scorer (`scripts/readiness.py`) runs 236 named tests: 236 pass.
- **Hard blockers HB1–HB8 all hold**, including HB3 ("authoritative state cannot be modified by an
  untrusted worker").
- **Qualification model** (`scripts/readiness_v2.py`): non-compensable gates per scope.
  - Core SDLC: QUALIFIED.
  - Security enforcement: QUALIFIED.
  - Runtime/platform: not assessed.
- **Full suite:** 3,118 passed, 1 skipped (a manual Touch ID round trip), 0 failed, with the cross-UID
  tests enabled.
- **Machine-dependent:** without the env var `NU_SDLC_TEST_AGENT_USER=nu-agent`, the 21 cross-UID tests
  skip, count as missing, and HB3 fails (intended: a skip is never a pass).

## The key mechanisms to review

### 1. State service (S5, HB3): `nu_sdlc/service.py`, `acl.py`, `inflight.py`, `service_client.py`

- The state is owned by the owner's OS user. Agents run as a separate hidden user `nu-agent` (uid 401).
- The service authenticates callers by the kernel's peer UID (`LOCAL_PEERCRED` on macOS, `SO_PEERCRED` on
  Linux), mapped to a role in an owner-only config.
- Protocol v1 (`docs/platform/STATE-SERVICE-PROTOCOL.md`):
  - about 30 allowlisted operations with per-argument validation;
  - no append, file-write or exec operation;
  - human-only operations refused;
  - request ids persisted across restarts;
  - strictly increasing per-session sequence numbers;
  - expiring, revocable sessions.
- Operations run serialized inside the existing CLI code. Every program started runs as the agent through
  `sudo -n -H -u nu-agent --`; the service refuses to start with a runner lacking `-H`. A real defect, found
  on the first cross-user run: without `-H` the agent kept the owner's HOME.
- Hardening:
  - ACL checks (macOS `ls -lde`; Linux `posix_acl` xattrs, default ACLs included);
  - symlink rechecks before each operation;
  - a single-service lock;
  - crash detection the gate reports.
- Evidence: 20 cross-UID attacks plus the HB3 test pass against a real second user. They include writing a
  correctly linked forged event by 9 file routes, a shadow state, an edited CLI copy, human impersonation,
  session reuse, replay, transition bypass, and forged release completion.

### 2. Human authorization: `nu_sdlc/human.py`, `nu_sdlc/keychain.py`, `nu_sdlc/_keychain/nu_sdlc_keychain.swift`

- Each human-only action asks for a passphrase at a terminal the CLI opens itself. An agent process
  (`CLAUDECODE=1`) is refused first.
- PBKDF2 derives a key. An HMAC over action, scope, name, nonce, time and the prior ledger hash is logged.
  `human audit` recomputes every HMAC.
- New: Touch ID mode (`docs/security/KEYCHAIN-TOUCH-ID.md`).
  - The derived key (never the passphrase) sits in the file-based login keychain. Its ACL trusts only the
    helper binary that stored it (by code hash).
  - The helper (ad-hoc signed, hardened runtime) has `store`, `mac` and `delete`, and never outputs the key.
  - `mac` builds the Touch ID prompt from the action and scope it will sign, asks once, then signs at most
    that one authorization. Earlier records get only ok/bad; ledger checkpoints may be signed.
  - Bounds: 1,000 messages, 1 MiB per line, 4 requests per session.
- Known limit: presence is enforced by the helper's own LocalAuthentication call, not by macOS on the item.
  The data-protection keychain needs an entitlement that an unsigned tool cannot get.
- Residual risk: a same-user agent can trigger the prompt. If the human approves a prompt they did not
  start, the agent gains one authorization for the displayed action and scope, never the key.

### 3. Evidence and scoring: `scripts/readiness.py`, `readiness_v2.py`, `evidence_snapshot.py`

- Level 5 is never awarded by a typed field. It needs an active per-criterion evidence contract, met by a
  snapshot that is:
  - recomputed from the ledgers;
  - anchored in a file outside every repository (mode 600, owned by the user);
  - at most 30 days old, and not ending in the future.
- Contracts state the observation, the opportunity (denominator), the failure, a minimum volume (rule of
  three), a minimum period, exclusions declared beforehand, and independent sampling.
- Governance: QUALIFIED requires a human-approved sha256 digest anchored outside the repository. The
  digest covers:
  - the hard blockers;
  - the qualification thresholds;
  - each criterion's state, tests and evidence contract;
  - the content of every named test file;
  - all test helpers and fixtures;
  - the scorer itself.

  Any edit voids the approval.
- Gate-result (IG1) and guard-refusal (IG2) events give level-5 denominators. Proposed contracts exist for
  all 48 criteria; only 3 are measurable from the ledger today.

### 4. Release and CI evidence (D3, D4): `nu_sdlc/deploy.py`, `ci.py`, `pr.py`, `release.py`

- **D3:**
  - Environments are human-classified (`local-sim`, `test`, `staging`, `production`). A version probe must
    print exactly the release commit (and the SBOM digest when one is on record).
  - Evidence goes stale after 24 h. Test evidence is never shown as production.
  - A failing environment holds non-hotfix work until that same environment passes or is rolled back.
- **D4:**
  - Only check runs from allowlisted apps count. Commit statuses count only when a human allowlists them.
  - Nine CI states.
  - Branch protection and rulesets are read for the PR's own base branch; each source's required app is
    checked separately.
- Live evidence (2026-12-11, public scratch repo):
  - a real failing and a real passing `github-actions` run on one commit;
  - protection read as enforced;
  - the host refused the merge while CI failed;
  - the story reached Done;
  - a real local deployment smoke passed, failed on ambiguous probe output, then passed with an unverified
    artifact.

## Known limits (please challenge, do not just confirm)

1. Same OS user for multiple agents: agents sharing `nu-agent` can use each other's service sessions.
   Tokens scope requests; they do not authenticate a process.
2. Nothing protects against root or the owner's own account.
3. Ledger integrity is not proof that the work is correct: agent-written checks can be weak.
4. The governance anchor file and the keychain helper are only as safe as the owner account.
5. Agent hooks (`_hooks/block_handwritten_state.py`) are a seatbelt, not a boundary. On this Mac the hooks
   use Apple's Python 3.9 through a `.pth` file, which is below the supported 3.10.
6. Only Claude Code on macOS is integrated. Codex, Gemini, Hermes, Linux and Windows are unsupported or
   unverified.
7. One AI model wrote, tested and reviewed all of this.

## Questions for you

1. Does the state service really make HB3 hold against a hostile process running as `nu-agent`? Look for
   any path to write state, forge an event, or make the gate accept forged completion.
2. Touch ID: is "the helper enforces presence, the keychain ACL pins the helper" sound? What could a
   same-user agent do with the helper, the keychain, or `DYLD_*` / `task_for_pid`? Is the ok/bad-only audit
   design leak-free?
3. Can the matrix author qualify without the human: through governance-digest gaps, readiness-scorer
   paths, or evidence-snapshot replay?
4. D3 and D4: can a forged or stale CI result, or a deploy probe, make a release look verified?
5. Is 80 / 100 with both scopes QUALIFIED an honest description? What would you require before calling it
   production-ready for unattended autonomous delivery?
6. What is the single highest-risk gap?

## Files to read, in order

`nu_sdlc/service.py`, `nu_sdlc/human.py`, `nu_sdlc/_keychain/nu_sdlc_keychain.swift`, `nu_sdlc/keychain.py`,
`scripts/readiness_v2.py`, `scripts/evidence_snapshot.py`, `nu_sdlc/ci.py`, `nu_sdlc/deploy.py`,
`docs/audit-100-readiness/threat-model.md`, `docs/security/KEYCHAIN-TOUCH-ID.md`,
`docs/platform/readiness.json`.

The repository is private: github.com/Fayaz-Deen/nu-sdlc.
