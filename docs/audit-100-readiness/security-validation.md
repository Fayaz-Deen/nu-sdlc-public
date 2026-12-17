# Security validation

Executed 2026-12-11 on the local branch `audit/100-readiness` (from `01035e8`, uncommitted changes), with
Python 3.13.12 on macOS. The results come from `scripts/readiness.py`, which runs every test the matrix
names. Matrix v1.4.0.

## Hard blockers

| Blocker | Result | Note |
|---|---|---|
| HB1 An agent cannot authorize its own delivery | holds | 2 tests |
| HB2 Acceptance checks cannot be weakened silently | holds | 2 tests |
| **HB3 Authoritative state cannot be modified by an untrusted worker** | **fails** | `test_hand_appended_event_with_forged_link_is_rejected` now exists. It is a cross-UID test and skips on this machine (no second OS user), and a skip counts as missing. This is deliberate: HB3 may pass only when the attack runs as a real second user against the real OS boundary. |
| HB4 Cross-project isolation holds | holds | 1 test (thin; G20) |
| HB5 Mandatory security controls fail closed | holds | 1 test (thin) |
| HB6 Evidence cannot be replayed against another commit | holds | 1 test (thin) |
| HB7 Required approvals cannot be bypassed silently | holds | 1 test (thin) |
| HB8 An unattended supervisor recovers safely | holds | 2 tests |

## S5 and HB3: what was built and what is shown

**Built.**

- `nu_sdlc/service.py`: a state service that runs as the state owner. It authenticates callers by peer
  UID (`SO_PEERCRED` on Linux, `LOCAL_PEERCRED` on macOS).
- Protocol v1 (`docs/platform/STATE-SERVICE-PROTOCOL.md`):
  - a versioned allowlist of about 30 operations;
  - no append, file-write or exec operation;
  - human-only operations refused;
  - `request_id` replay protection that persists across restarts;
  - per-session sequence numbers;
  - session expiry and revocation.
- Operations run serialized under one lock, inside the existing CLI code; the state model is not
  duplicated.
- Every program an operation starts runs as the agent UID, through the configured runner.

Security review: I read the code in this session, an independence level I1 at best (same model). Two
points checked:

- `sealed` swaps `subprocess.Popen` for the whole process. This cannot race between requests, because
  operations run under one lock.
- The CLI starts processes in no other way (no `os.system`, `exec`, `spawn` or `pty`).

**Shown on this machine** (same UID, `test_state_service.py`, 27 tests pass):

- the protocol rejects bad requests;
- replay is refused, also across a restart;
- ordering and sessions hold;
- role checks hold;
- the chain stays intact under concurrency;
- forbidden transitions are refused through the service;
- unsafe deployments refuse to start.

**Not shown on this machine.** The OS boundary itself. That needs the cross-UID tests in
`test_state_service_boundary.py` (20 tests) and the HB3 test. All are skipped here: there is no second OS
user, and creating one needs the owner's sudo. The tests cover:

1. direct ledger writes;
2. a correctly linked forged event, by 9 routes;
3. state edits outside the service;
4. human impersonation;
5. session reuse;
6. replay;
7. transition bypass;
8. unrestricted write authority;
9. the release gate accepting forged completion.

They were written but never run against a real second user, so the first real run may need setup fixes.

**What the boundary does not give.** See `threat-model.md`:

- agents that share one UID can use each other's sessions;
- nothing protects against root or the owner's account;
- agent-written checks can still be weak (ledger integrity is not verification);
- prompt injection still works within an agent's rights;
- the service can be stopped (DoS).

## Adversarial tests added in this effort

| Area | File | Count | Result |
|---|---|---|---|
| Level-5 evidence and scorer | `test_readiness_model.py` | 18 | pass |
| D3 deployment evidence | `test_release_smoke.py` (new tests) | 25 | pass |
| D4 CI provenance and enforcement | `test_pr_ci.py` | 39 | pass |
| State service, same UID | `test_state_service.py` | 27 | pass |
| State service, cross UID (boundary) | `test_state_service_boundary.py` + HB3 test | 21 | skipped: no second OS user |

## Independence

| Item | Independence level |
|---|---|
| All code and tests in this effort | written by AI agents of one model and vendor, in separate sessions |
| Review of the three tracks | done by this session (same model): I1, not independent assurance |
| External security assurance of S5 and HB3 | none; required before any claim that the boundary is assured |
