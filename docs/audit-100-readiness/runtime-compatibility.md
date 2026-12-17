# Runtime and operating-system compatibility

Status 2026-12-11, at `main` `01035e8`. Labels: **[Fact: code]** read in the repository,
**[Fact: observed]** seen on this machine, **[Fact: docs]** from the runtime's own documentation,
**[Assumption]**, **[Open question]**.

## Summary

Claude Code on macOS is the only combination nu-sdlc has run in. It is not "production-supported" under
the definitions below, because no runtime adapter or lifecycle-integration test exists yet. Every other
runtime and operating system is **unsupported** today. Nothing on this page counts toward a 100/100 core
score, and no universal readiness claim may include these combinations.

## Runtimes

Stages, each needing the one before:

1. Documented.
2. Adapter implemented.
3. Basic execution tested.
4. Lifecycle integration tested.
5. Security enforcement tested.
6. Adversarial bypass tested.
7. Production-supported.

| Runtime | Version here | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| Claude Code | 2.1.332 [Fact: observed] | yes | no adapter; the integration is built in (`_hooks/`, `install.py`, `scripts/run.sh`) [Fact: code] | yes: used to build this repo, and by the evals harness [Fact: observed] | partial: `test_supervisor` drives `run.sh` with a fake `claude`; no live lifecycle test [Fact: code] | partial: guard hook unit tests on synthetic payloads; Bash refusals observed live in this session [Fact: observed] | partial: `scripts/adversarial.sh` (15 scenarios) and `test_adversarial_integrity.py` attack the CLI and hook, not the runtime's own bypass paths | no |
| OpenAI Codex CLI | 0.139.0 [Fact: observed] | yes (hooks documented) [Fact: docs] | no | no | no | no | no | no |
| Gemini CLI | not installed [Fact: observed] | yes [Fact: docs] | no | no | no | no | no | no |
| Hermes Agent | v0.16.0 [Fact: observed] | yes [Fact: docs] | no | no | no | no | no | no |

Any agent can call `python3 -m nu_sdlc ...` from a shell. That is not support:

- Session identity: `CLAUDECODE=1` is the only agent marker [Fact: code].
- Tool interception: Claude PreToolUse only.
- Human-only refusals: rely on `CLAUDECODE` and the terminal check.
- Subagent behaviour, cancellation, resume and evidence recording: written for Claude only.

`docs/platform/MULTI-AGENT-PLAN.md` holds the plan, including what each runtime's hooks document and where
they fail open.

## Operating systems

| OS | Status | Evidence |
|---|---|---|
| macOS (Darwin 27, arm64) | Runs; the full suite passes on Python 3.13 | [Fact: observed] this machine; see `test-results.md` |
| Linux | Unverified | CI defines Python 3.10 and 3.13 on `ubuntu-latest` [Fact: code], but Actions is billing-blocked on the private repo, so it has not run recently [Fact: observed in earlier sessions]. No local Linux run in this audit. |
| Windows | Unsupported | See below |

Windows blockers [Fact: code]:

- `locks.py` and `decisions.py` run with no lock when `fcntl` is missing (an untested branch).
  `projects.py` imports `fcntl` and raises.
- `scripts/run.sh`, `scripts/validate.sh` and `scripts/adversarial.sh` are bash.
- The supervisor uses POSIX process groups.
- `release.py`, `floor.py` and `verify.py` run configured commands with `shell=True`, meaning `/bin/sh` on
  POSIX and `cmd.exe` on Windows, with different quoting.
- Hooks call `python3`.

## Python versions

`requires-python = ">=3.10"` [Fact: code]. This audit ran only Python 3.13.12 [Fact: observed].
Python 3.10 to 3.12 are unverified here. The system `python3` on this machine is 3.9.6, which is
unsupported, and `status` warns about it.
