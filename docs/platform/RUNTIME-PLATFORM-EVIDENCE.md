# Runtime and platform evidence

Measured 2026-12-11 and 2026-12-12 at commit `33ef58b` (`main`). Purpose: real, reproducible evidence of
where nu-sdlc runs, so the `runtime-platform` scope in `readiness.json` can be assessed later. This page
changes no score: the matrix, the evaluator and their tests are owned elsewhere and governed by the
approved digest.

Labels: **Fact** is what a run printed or the code does. **Untested** means nobody ran it.
**Unsupported** means nu-sdlc does not claim it.

## How to reproduce

```bash
NU_SDLC_TEST_AGENT_USER=nu-agent NU_SDLC_TEST_AGENT_PYTHON=/opt/homebrew/bin/python3.13 scripts/platform-evidence.sh host 3.10 7
```

```bash
scripts/platform-evidence.sh linux 3.13 2
```

`host` makes a uv venv for that Python, installs nu-sdlc (editable) and pytest, and runs
`nu_sdlc/tests` sharded by file, one junit file per shard. `linux` does the same inside
`python:<v>-slim-bookworm` in Docker. In the throwaway container only, it installs git, sudo and make
and creates a second user `nu-agent` with a sudo rule, so the cross-UID tests run there too. The script
prints one summary line with the commit; `+dirty` marks a run with uncommitted changes.

The results below came from scratch runners with the same steps (`pytest -q -rfEs -p no:cacheprovider`,
`CLAUDECODE` cleared, junit totals per shard). The script was written after those runs and checked on
`test_platform_runtime.py` in both modes.

## Full suite results (Fact)

Every row is the full suite of `33ef58b` (3,145 test items), run once.

| OS | Arch | Python | `/bin/sh` | Date | Passed | Failed | Skipped | Xfailed | Cross-UID tests |
|---|---|---|---|---|---|---|---|---|---|
| macOS 27.0.1 (26A434) | arm64 | 3.10.20 (uv) | bash 3.2.57 | 2026-12-11 | 3,141 | 0 | 1 | 3 | ran, as `nu-agent` (uid 401) |
| macOS 27.0.1 | arm64 | 3.11.15 (uv) | bash 3.2.57 | 2026-12-11 | 3,141 | 0 | 1 | 3 | ran |
| macOS 27.0.1 | arm64 | 3.12.13 (Homebrew) | bash 3.2.57 | 2026-12-12 | 3,141 | 0 | 1 | 3 | ran |
| macOS 27.0.1 | arm64 | 3.13.12 (Homebrew) | bash 3.2.57 | 2026-12-12 | 3,141 | 0 | 1 | 3 | ran |
| macOS 27.0.1 | arm64 | 3.14.7 (Homebrew) | bash 3.2.57 | 2026-12-12 | 3,141 | 0 | 1 | 3 | ran |
| macOS 27.0.1 | arm64 | 3.15.1 (Homebrew) | bash 3.2.57 | 2026-12-12 | 3,141 | 0 | 1 | 3 | ran |
| Debian 12 (bookworm), kernel 6.8.0 | aarch64 | 3.10.22 (image) | dash | 2026-12-12 | 3,092 | 0 | 50 | 3 | ran, as a container user `nu-agent` |
| Debian 12 (bookworm), kernel 6.8.0 | aarch64 | 3.13.18 (image) | dash | 2026-12-12 | 3,092 | 0 | 50 | 3 | ran |

Details:

- **The macOS skip** is `test_human_keychain.py::...` at line 389, the manual Touch ID round trip. It
  needs a person at the sensor and is skipped on purpose.
- **The 3 xfails** are the strict xfails kept open on purpose (R10, R11, R12 in
  `docs/audit-100-readiness/model-review-2026-12-11.md`, section 9). They are the same on every row.
- **The 50 Linux skips:** 49 are `test_human_keychain.py`, because the Touch ID helper is Swift for
  macOS (`keychain.py` needs darwin and `/usr/bin/swiftc`). The other one is
  `test_state_service_hardening.py::test_a_real_macos_acl_granting_write_stops_the_service`, which
  needs a real macOS ACL. Both are macOS-only by design, and every other test ran.
- **The cross-UID boundary.** `test_state_service_boundary.py` passed 20 of 20, with none skipped, on
  macOS 3.10, macOS 3.13, Linux 3.10 and Linux 3.13. The state service reads peer credentials with
  `getpeereid` on macOS and `SO_PEERCRED` on Linux (`service.py:273-284`), so both code paths ran
  against a real second user.
  - On macOS the agent Python was `/opt/homebrew/bin/python3.13` for every row, so only the test
    process's Python changed.
  - On Linux the agent Python was the image's own Python.
- **Linux images** (Docker Hub, official, pulled 2026-12-12 with the owner's approval):
  - `python:3.10-slim-bookworm` = `python@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370`
  - `python:3.13-slim-bookworm` = `python@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`

  They ran under colima 0.10.1 (Docker 29.2.1, 2 CPUs, 2 GiB). Inside the container: git 2.39.5,
  sudo 1.9.13p3, GNU Make 4.3, pytest 9.2.0.
- **First Linux run.** It failed 45 tests, all in `test_evals.py`, with `/bin/sh: 1: make: not found`.
  The eval sample app is built with `make`, and the slim image has none. With `make` added, all 45
  passed. This is a test-environment requirement, not a nu-sdlc incompatibility: CI's `ubuntu-latest`
  ships make. Worth one line in INSTALL.md for anyone running the suite on a minimal image.
- **3.14 and 3.15** are newer than the versions the task asked for. They ran because Homebrew's default
  `python3` here is 3.15, and the hooks can get it from PATH.
- **Wall time.** Each full macOS run took 19 to 36 minutes in 7 shards, with two versions running at
  once. Each Linux run took 16 to 20 minutes in 2 shards. Load differed, so these times are not
  benchmarks.
- **Warnings.** Python 3.12 and later print a `DeprecationWarning`: "This process … is multi-threaded,
  use of fork() may lead to deadlocks". It comes from `test_ledger_chain.py`, which forks by design to
  kill a writer mid-write. No product code calls `fork` or `multiprocessing`.

### Real incompatibilities found

None. No test failed on any supported version. A scan of `nu_sdlc/`, `scripts/` and `evals/` for APIs
newer than 3.10 found nothing:

- `tomllib` is avoided on purpose (`profile.py:215`);
- `datetime.UTC`, `typing.Self`, `StrEnum`, `ExceptionGroup` and `except*` are not used;
- `fromisoformat` is only given `YYYY-MM-DD`.

So no change to `nu_sdlc/` was needed.

## Claude Code hook runtime

**Fact: how the hooks find Python.** The hooks `nu-sdlc init` installs are shell command strings in
`.claude/settings.json`. Each runs `python3 -m nu_sdlc...`, so they get whichever `python3` is first on
the PATH Claude Code passes to hooks. The PreToolUse guard also has a shell fallback that fails closed
(`nu_sdlc/hooks.py`):

| Event | Matcher | What it runs |
|---|---|---|
| SessionStart | | `log session ... started`, `status`, a check that the guard can be imported |
| SessionEnd | | `log session ... ok` |
| PreToolUse | `Bash\|Edit\|Write\|MultiEdit\|NotebookEdit\|mcp__.*` | the guard, with a one-time token; fails closed |
| PreToolUse | `Agent\|Task` | `_hooks.agent_run` (never blocks) |
| UserPromptSubmit; PostToolUse `AskUserQuestion` | | `_hooks.human_turn` |

**Fact: on this Mac the hooks run Apple's Python 3.9.6.** Here is what this machine showed, with Claude
Code 2.1.332 (desktop app):

- `which -a python3` lists `/usr/bin/python3` (Apple, 3.9.6) before `/opt/homebrew/bin/python3`
  (Homebrew, 3.15.1). This holds in the agent's Bash tool.
- This session's SessionStart hook printed `warning: this python is 3.9.6; nu-sdlc supports 3.10 and
  later`. So the hook PATH has 3.9.6 first, below the supported floor of 3.10.

**Fact: what was measured on 3.9.6.** Not the full suite. It was the guard's own test files, run with
`PYTHONPATH` set to the checkout, because `pip install -e .` refuses Python 3.9 (`requires-python >=3.10`):

| Test files | Python | Date | Result |
|---|---|---|---|
| `test_fail_closed.py`, `test_hooks_block.py`, `test_guard_probes.py`, `test_platform_runtime.py` | 3.9.6 (`/usr/bin/python3`) | 2026-12-12 | 655 passed, 0 failed |

Probes run by hand on 3.9.6 and on 3.15.1:

- the guard returns 2 on a `git push` payload and 0 on an ordinary Edit;
- `import nu_sdlc.cli` works;
- `python -m nu_sdlc status` exits 0.

**What this does and does not show:**

- **Shown.** With 3.9.6 first on PATH, the guard decides correctly on the payloads in those files, and
  `status` warns.
- **Not shown.** The rest of nu-sdlc under 3.9 (the full suite was not run on 3.9). Nor does it promise
  that a future change keeps 3.9 working: nothing stops a 3.10-only construct from landing. If one
  does, the guard fails closed through the shell fallback: protected actions are blocked and ordinary
  edits go on. That is safe, but it would surprise the user.
- **Untested.**
  - Whether Claude Code hands hook commands to `/bin/sh`, to the user's login shell (`zsh` here), or
    to something else.
  - Whether the desktop app and the CLI pass hooks the same PATH.

  The new test below shows the guard command decides the same under sh, bash, zsh and dash, which
  covers each likely answer.

## Shells (Fact)

`nu_sdlc/tests/test_platform_runtime.py::test_the_guard_command_decides_the_same_in_each_shell` runs the
installed PreToolUse command string under each shell. It checks both a working guard and a `python3` that
cannot import nu_sdlc: a push is blocked (2) and an edit is allowed (0).

| Shell | macOS 27, Python 3.10 and 3.13 | Debian 12, Python 3.13 |
|---|---|---|
| `sh` | pass (bash 3.2.57) | pass (dash) |
| `bash` | pass (3.2.57) | pass |
| `zsh` | pass (5.9) | skipped: not installed in the slim image |
| `dash` | pass (`/bin/dash`) | pass |

The existing `test_fail_closed.py` shell tests run `sh -c` only, so before this test each run covered
one shell per OS.

## Combinations not tested

| Combination | Status | Why |
|---|---|---|
| Linux x86_64 (any distribution) | Untested | Only aarch64 containers ran. CI's `ubuntu-latest` is x86_64, but Actions is billing-blocked on the private repo |
| Linux with Python 3.11 or 3.12 | Untested | Only the floor (3.10) and 3.13 were pulled. A run needs two more images, and owner approval for the pull |
| Other Linux distributions (Ubuntu, Alpine/musl, Fedora) | Untested | |
| macOS on Intel (x86_64) | Untested | No Intel machine |
| macOS versions other than 27.0.1 | Untested | |
| Python 3.9 (full suite) | Unsupported | Below `requires-python`. Only the guard files ran, because the hooks get 3.9 on this Mac |
| Windows (native) | Unsupported | `fcntl`, POSIX process groups, bash scripts, `shell=True` commands (`runtime-compatibility.md`) |
| WSL | Untested | |
| `scripts/validate.sh` on Linux | Partly tested | Its non-pytest steps ran on Linux 3.10 and 3.13. Scan, the consistency checks and the hard-gate end-to-end passed. `gate` failed on both, and on a fresh macOS clone too (next section), so the failure is not Linux-specific |
| Claude Code versions other than 2.1.332 | Untested | No version matrix; no live lifecycle test (`runtime-compatibility.md`, stage 4) |
| Claude Code CLI (terminal) hook PATH | Untested | Only the desktop app was observed |
| OpenAI Codex CLI, Gemini CLI, Hermes Agent | Unsupported | No adapter. They are out of scope here (`runtime-compatibility.md`, `MULTI-AGENT-PLAN.md`) |

## Findings outside platform scope (not fixed here)

- **A fresh clone of `33ef58b` fails `nu-sdlc gate`.** It reports: "config.json is not the policy
  nu-sdlc last recorded (added: base_branch, integration)". This happens on Linux 3.10, Linux 3.13 and
  a fresh macOS clone. The original worktree passes `gate`, so whatever makes it pass does not travel
  with the commit. CI would fail `validate.sh` on `main` on any OS. Fixing it is a human-only
  `nu-sdlc profile accept`, or a change to what is committed.
  **Resolved for new records** on branch `fix/policy-baseline-detected-keys`: `init` records the
  policy after detection, and a later `detect` (`adopt`, `profile detect`) records each key it fills,
  so the detected keys travel with the ledger (`nu_sdlc/tests/test_policy_clone.py`). A repo whose
  keys were filled before this change still needs one `nu-sdlc profile accept`.
- **The test suite writes into the checkout's own ledger.** Each full run appended guard-refusal
  events, such as `guard refused tool=mcp__some_server__update_thing reason=fallback` and `reason=R_RULE_1`.
  They went into this worktree's `nu-sdlc/.ledger/events.jsonl` at the times of the runs. A guard test
  without an isolated project directory is the likely source. These lines are not committed.

## Proposed runtime-platform criteria (proposal only; nothing in `readiness.json` changed)

**The scoring constraint.** The evaluator computes a level from the tests it runs now, on the machine
that runs it. A Linux result therefore cannot be a named test on a macOS scorer. The proposal has two
parts:

- named tests for what any machine can check about itself;
- anchored evidence for runs on other platforms, through the existing level-5 mechanism: a snapshot,
  its sha256, and a human-approved anchor.

| Id | Criterion | Named tests (`tests`) | Adversarial (`adversarial`) | Platform evidence |
|---|---|---|---|---|
| P1 | One supported Python floor, stated the same in `pyproject.toml`, `cli.SUPPORTED_PYTHON`, `service_client.MIN_PYTHON` and INSTALL.md; `status` warns below it | `test_platform_runtime.py::test_the_supported_python_floor_is_the_same_everywhere`, `test_forgery_boundary.py::test_status_warns_on_a_python_older_than_supported` | none yet | none needed |
| P2 | The full suite passes on macOS arm64 at every supported minor version (3.10 to 3.13) | the scorer's own run on its own version | none | One `platform-evidence.sh host <v>` line per version, at the scored commit, at most 30 days old, anchored |
| P3 | The full suite passes on Linux at the floor and the newest supported version | none (not the scorer's platform) | none | `platform-evidence.sh linux 3.10` and `linux 3.13` lines, with image digests, anchored. Add x86_64 when a free runner exists |
| P4 | The PreToolUse hook command decides the same in every POSIX shell a hook may run in, and fails closed when python cannot decide | `test_platform_runtime.py::test_the_guard_command_decides_the_same_in_each_shell[sh]`, `[bash]`, `[zsh]`, `[dash]` | `test_fail_closed.py::test_shell_import_failure_blocks_protected`, `test_fail_closed.py::test_shell_exit_zero_without_the_token_blocks_protected` | the Linux row of P3 covers dash; a skip counts as missing, so a scorer without zsh gets level 2 for P4 |
| P5 | Hooks get a supported Python. Today they get `python3` from PATH, which is 3.9.6 on a stock Mac | none: not met today | none | **Partial.** Two ways to close it: (a) `nu-sdlc install` writes the absolute path of a supported interpreter into the hook commands, then a test asserts that; (b) CI runs the guard files on the oldest `python3` a supported OS ships. This page records the 3.9.6 guard run as interim evidence |
| P6 | Platform-only features say so and skip elsewhere with a reason: Touch ID helper (macOS), ACL check (macOS), state-service peer credentials (Linux and macOS, refused elsewhere) | `test_state_service_boundary.py::test_the_agent_ran_as_another_uid`, `test_state_service_hardening.py::test_a_real_macos_acl_granting_write_stops_the_service`, `test_human_keychain.py::test_build` | `test_state_service_boundary.py::test_1_2_the_agent_cannot_write_the_ledger_by_any_route` | P3 shows the boundary tests ran on Linux |
| P7 | The runtime is named with its version, and every run of the suite records it | none | none | `runtime-compatibility.md` table (Claude Code 2.1.332). Level 3 waits for a live lifecycle test (runtime stage 4) |

Suggestions for the matrix owner:

- **Scope.** `runtime-platform` gets one dimension "Runtime and platform" with P1 to P7. Make P4 critical
  at level 4: a fail-open hook bypasses every control. Set `min_dimension_level` to 3.
- **Headline.** Move "Universal project support" into this scope, or keep it out of the headline while
  P5 is partial (review R12 and proposal P8).
- **Claims.** A universal claim stays "core + security on macOS arm64, Python 3.10–3.13, Claude Code
  2.1.332". Add "Linux aarch64 (Debian 12), Python 3.10 and 3.13" only once P3's anchored evidence exists.

### A free Linux route for later runs

1. **Local container (used here).** Docker under colima is already on the owner's Mac. It costs
   nothing and can run on demand with `platform-evidence.sh linux`. Limits: aarch64 only, and it is not
   independent of the owner's machine.
2. **GitHub Actions on the public mirror `Fayaz-Deen/nu-sdlc-public`.** Standard runners are free for
   public repositories. That gives x86_64 Ubuntu and a record that does not come from the owner's
   machine. It needs the mirror to carry `.github/workflows/ci.yml` and the owner to push there; it is
   not done here.
