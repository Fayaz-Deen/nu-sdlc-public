# Owner actions

Only what an agent cannot do. Commands are for this Mac. Run them from `~/nu-sdlc`, after the
uncommitted work is committed.

## A. OS isolation and HB3: DONE 2026-12-11

A1 and A2 were run by the owner. A3 to A5 were run afterwards:

- preflight: all ok;
- boundary tests: 21 passed, 0 skipped;
- HB3 holds; v1 79.0.

The commands below are kept for another machine, and for the rollback.

**Re-run on this machine.** Set `NU_SDLC_TEST_AGENT_USER=nu-agent` and
`NU_SDLC_TEST_AGENT_PYTHON=/opt/homebrew/bin/python3.13`. Without them the boundary tests skip and HB3
fails.

**Runner.** Use `sudo -n -H -u nu-agent --`. The service refuses to start without `-H`.

## A (reference). OS isolation and HB3 (sudo; about 5 minutes; changes no repository or file you own)

Batch A creates one hidden user and one group, and adds one sudoers rule that lets **you** act as that
user, never the reverse. It changes no ownership and no mode of any repository, home folder or state
folder: the HB3 tests build their own deployment under `/tmp`. A rollback is at the end.

**A1. Agent group and user** (hidden, no login shell, no password, no admin, no sudo of its own).

    sudo dseditgroup -o create -r "nu-sdlc agents" nu-agents
    AGENT_UID=$(dscl . -list /Users UniqueID | awk '{u[$2]=1} END {for (i=401; i<500; i++) if (!(i in u)) {print i; exit}}')
    AGENT_GID=$(dscl . -read /Groups/nu-agents PrimaryGroupID | awk '{print $2}')
    echo "uid=$AGENT_UID gid=$AGENT_GID"
    sudo dscl . -create /Users/nu-agent
    sudo dscl . -create /Users/nu-agent UniqueID "$AGENT_UID"
    sudo dscl . -create /Users/nu-agent PrimaryGroupID "$AGENT_GID"
    sudo dscl . -create /Users/nu-agent UserShell /usr/bin/false
    sudo dscl . -create /Users/nu-agent RealName "nu-sdlc agent"
    sudo dscl . -create /Users/nu-agent NFSHomeDirectory /var/nu-agent
    sudo dscl . -create /Users/nu-agent Password '*'
    sudo dscl . -create /Users/nu-agent IsHidden 1
    sudo mkdir -p /var/nu-agent && sudo chown nu-agent:nu-agents /var/nu-agent && sudo chmod 700 /var/nu-agent
    id nu-agent

Expected:

- the `echo` prints two numbers;
- `id nu-agent` prints `uid=4xx(nu-agent) gid=<n>(nu-agents) ...`.

**A2. One sudoers rule: you may run programs as `nu-agent`.** It is validated before it is installed, so
a typo cannot break sudo.

    printf '%s\n' "$USER ALL=(nu-agent) NOPASSWD: ALL" > /tmp/nu-sdlc-test.sudoers
    sudo visudo -cf /tmp/nu-sdlc-test.sudoers && \
      sudo install -m 440 -o root -g wheel /tmp/nu-sdlc-test.sudoers /etc/sudoers.d/nu-sdlc-test
    rm /tmp/nu-sdlc-test.sudoers
    sudo -n -u nu-agent /usr/bin/id -un
    sudo -l -U nu-agent

Expected:

- `parsed OK`;
- `nu-agent`;
- `User nu-agent is not allowed to run sudo on <host>.`

Why `ALL` and not a command list: the service's runner, and the tests, start arbitrary programs as the
agent (git, the agent's own verify commands). The rule only ever drops privileges: from you to a user
with no rights. It grants the agent nothing.

**A3. Preflight** (read-only). uv provides pytest without changing your Python.

    uv run --no-project --python 3.13 --with pytest python -m nu_sdlc service check --preflight \
      --agent nu-agent --python /opt/homebrew/bin/python3.13

Expected: every line `[ok]`, then `preflight: 0 to fix`. This was checked today without the user: it
reports `4 to fix`, all saying the user is missing.

**A4. The boundary tests** (the only tests that can close HB3).

    env -u CLAUDECODE -u NU_SDLC_ASSETS -u NU_SDLC_STATE \
      NU_SDLC_TEST_AGENT_USER=nu-agent NU_SDLC_TEST_AGENT_PYTHON=/opt/homebrew/bin/python3.13 \
      uv run --no-project --python 3.13 --with pytest python -m pytest -q -rs \
      nu_sdlc/tests/test_state_service_boundary.py \
      nu_sdlc/tests/test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected

Expected: `21 passed`, and no `s` in the progress line. A skip is never a pass.

- **A failure is a real finding.** Send the output back unchanged; do not edit the tests to pass.
- **This has never run against a real second user.** The first run may need setup fixes.

**A5. Rescore.**

    env -u CLAUDECODE uv run --no-project --python 3.13 --with pytest python scripts/readiness.py

HB3 holds only after A4 passes.

**Rollback** (removes everything Batch A added):

    sudo rm -f /etc/sudoers.d/nu-sdlc-test
    sudo dscl . -delete /Users/nu-agent
    sudo dseditgroup -o delete nu-agents
    sudo rm -rf /var/nu-agent

**What Batch A does not do.** It does not deploy the service for a real product repo. That is steps 2 to
8 of `scripts/state-service-setup.sh`, which change the ownership of a repository. Do it later, per repo,
after A4 passes.

## B. Governance, real CI and branch protection, deployment evidence

**B1. Approve the qualification thresholds.**

- Read the `qualification` block in `docs/platform/readiness.json` (`scoring-model.md` explains each
  gate).
- To approve, set `"status": "approved"` there.
- Approve the digest with Touch ID (or the passphrase), in your own terminal in `~/nu-sdlc`, after the
  final commit, because the digest covers the files as they are. Since the 2026-12-11 review fix, a line
  appended to `~/.config/nu-sdlc/evidence-anchors.jsonl` approves nothing (`--governance-line` is gone):

      cd ~/nu-sdlc
      nu-sdlc init --no-install --no-hooks          # once: this checkout has no nu-sdlc/config.json yet (commit it)
      nu-sdlc human enroll --name <your name>       # once: you already hold a passphrase on this machine
      nu-sdlc human keychain enable --name <your name>   # once, if Touch ID is not on for that name yet
      nu-sdlc readiness approve                     # shows the digest; Touch ID approves it

  The command calls `human.authorize` (action `readiness-approve`, scope `governance=<digest>`) and writes
  one ledger record citing the nonce. Only the latest approval counts: approving another digest voids the
  earlier ones. `python3 scripts/readiness.py` then prints `approved by <you> through human.authorize`.
- The digest covers:
  - every field of every criterion, the hard blockers and the `qualification` block;
  - every named test file, the test helpers and the fixtures;
  - every `conftest.py` in the repository, and the root `pyproject.toml`, `pytest.ini`, `setup.cfg` and
    `tox.ini`;
  - the three scorer scripts.

  Any later edit to those needs a new `nu-sdlc readiness approve`. The P5-P8 change (model review
  section 10) edits the scripts, two test files and the matrix, so after it merges, approve again in
  `~/nu-sdlc` on the merged `main`, then run `nu-sdlc human audit`.
- The gate holds no secret. Under one OS user an agent could still forge an authorization straight into
  the ledger; `nu-sdlc human audit` finds it. Run the audit after approving. Real separation still needs
  the service to own state (Batch A).

**B2. Decide the hold policy.** Choose one of options A to D in `deployment-ci.md`. Today a failing
environment holds non-hotfix work until that same environment passes or is rolled back.

**B3. Decide PR base-branch strictness.** Should Done be refused when the PR's base branch is not the
profile's `base_branch`? Today it is allowed when that branch is protected.

**B4 and B5 in one run.** Use `bash scripts/owner-b4.sh <github-user> [--with-smoke]`, run yourself in a
terminal. It follows the steps below and stops before every outward or human-only step.

**B4. Real remote CI and protection (D4).** Follow `deployment-ci.md`, section 4, steps 0 to 7. You will
need:

- a public scratch repository (Actions and rulesets are free there);
- live captures into `nu_sdlc/tests/fixtures/gh_ci_live/`;
- one passing and one failing PR through `pr sync`;
- the protection reads.

The two live-capture tests must then pass.

**B5. Deployment evidence (D3).** Section 4, last step: one `release smoke` against a local static
deployment classed `test`, with `release.version_probe` printing the commit and the artifact digest. Never
class it `production`.

## C. Independent review and level-5 evidence

**C1. Independent review.** Hand `review-checklists.md` to a human reviewer. The S5 and HB3 items go to
an external assessor, or at least a model from another vendor. A review by the model that wrote the code
is not independent.

**C2. Level-5 evidence.**

- Choose which contracts in `level5-contracts.proposed.json` to activate, and pre-register their windows.
- Measurable from the ledger today: V1, D3 and D4. IG1 and IG2 now give gate-result and guard-refusal
  denominators.
- Contracts using them still need writing and your approval.

## D. Cleanup (after the commit; deletes only obsolete local work)

Every branch below has no commit that is not on `main`, or its content reached `main` through a
cherry-pick (checked 2026-12-11). Every worktree's changes are merged into `audit/100-readiness`.

    for w in agent-a3ecde36e91b3caf9 agent-a9be6e8ad9332ab54 agent-aabd607dd038932b5 \
             agent-a1a0f54cf64be23b2 agent-a95942b2cc3705dc8 agent-afce41557d6fb7a4c \
             eval-release-gate-04c212 phase3-reviewer-identity-7fb678; do
      git worktree unlock .claude/worktrees/$w 2>/dev/null
      git worktree remove --force .claude/worktrees/$w
    done
    git worktree remove --force /private/tmp/claude-504/s/505890694067/scratchpad/wt-main
    git worktree prune
    git branch -D worktree-agent-a3ecde36e91b3caf9 worktree-agent-a9be6e8ad9332ab54 worktree-agent-aabd607dd038932b5 \
      worktree-agent-a1a0f54cf64be23b2 worktree-agent-afce41557d6fb7a4c \
      claude/adversarial-level3-b460e0 claude/eval-release-gate-04c212 feat/adversarial-and-eval-gate \
      docs/multi-agent-plan feat/architecture-cycles-deps feat/scorecard-model-suggestion \
      feat/smoke-failure-decision docs/readiness-a4-m4-smoke feat/sbom-recipe

Kept: `docs/audit-2026-12-10/` (yours). The out-of-date brief `docs/platform/READINESS-TO-100-REVIEW.md`
can be deleted.
