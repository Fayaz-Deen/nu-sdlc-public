# Production readiness checklist (client work, supervised mode)

Tick every line before an engagement uses nu-sdlc on a client repository. A line you cannot tick is a
reason not to start, or a risk the client agrees to in writing.

## Machine

- [ ] `python3 --version` is 3.10 or newer, first on PATH, in the shell and in the Claude Code app.
- [ ] `nu-sdlc doctor` prints `READY for supervised operation` in the client repository.
- [ ] The human enrolled before any agent session there (`enroll` is the first human event in the ledger).
- [ ] `nu-sdlc human audit` passes, with no `--name` (every enrolled name), and `doctor` shows no agent
      activity before the first enrollment and no enrollment you did not authorize.
- [ ] The installed CLI and its Python environment were never writable by an agent session before the audit;
      on one OS user this cannot be guaranteed, so the audit is a check, not proof (README, "Trust boundary").
- [ ] No story changes `.claude/` (the gate refuses it); agent configuration changes only through `nu-sdlc install`.

## Repository and host

- [ ] The base branch is protected on the git host: pull request required, required checks, no
      force-push, no deletion, no bypass. Check the effective rules (`gh api repos/<o>/<r>/rules/branches/<base>`).
- [ ] At least one reviewer other than the author approves, or the client accepts that there is none.
- [ ] CI runs the client's tests on every pull request.
- [ ] `nu-sdlc init` wrote `transition_records`, `human_auth_required` and `security_review_required`
      as true in `nu-sdlc/config.json`.

## Process

- [ ] Every release goes through `nu-sdlc human audit`, then `nu-sdlc release record`, by the enrolled human.
- [ ] Deployment credentials are the human's, not the agent's environment.
- [ ] Hard-gate stories are signed off by the human (`nu-sdlc signoff`).
- [ ] The client knows: the agent runs as the developer's user; local delivery state is evidence, not
      proof; unattended runs are not supported.

## Evidence for the engagement record

- [ ] The commit of nu-sdlc in use, and its CI result.
- [ ] The latest live-evaluation result and its commit (`docs/adaptive-orchestration/security-hardening/16-LIVE-EVALUATION-RESULTS.md`).
- [ ] The open items of `.../19-OWNER-ACTIONS.md`, each done or accepted.
