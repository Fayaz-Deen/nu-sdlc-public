# 09 — Remaining risks

| # | Risk | Severity | Category | Why it stays | What closes it |
|---|---|---|---|---|---|
| RR1 | A same-user script forges a consistent history and reaches `RELEASE_READY` (A3) | High | Owner decision | the ledger and files have no secret under one OS user | Option B (separate OS user) |
| RR2 | A same-user script forges `RELEASED` (A7, A8); the gate and `status` cannot tell | High | Owner decision / human process | symmetric check values need the passphrase to check | run `nu-sdlc human audit` before relying on `RELEASED` (now prompted by `status`); Option B |
| RR3 | Self-enrollment through a pseudo-terminal while no human is enrolled on the machine (A9) | High | Human process | nobody exists to vouch | enroll a human right after installing, on every machine; Option B |
| RR4 | No protected branch on either repository; the private one cannot have one on its plan | High | Owner decision, operational | external, paid for the private repo | apply `github-ruleset-main.json` to the public repo; upgrade, publish or accept for the private one |
| RR5 | The agent can edit the CLI, the guard, the hooks (A24) | High | Owner decision | same user | Option B |
| RR6 | Review independence is typed names (T12) | Medium | Design limit | no reviewer identity exists | hard-gate sign-off for risky work; Option B with a second human |
| RR7 | Hooks run `/usr/bin/python3` 3.9.6 on the owner's machine | Medium | Operational | PATH order | put a 3.10+ `python3` first; `status` warns until then |
| RR8 | Live evals stale: the last full tier (31/37) predates `0549013`, `525ecda` and this branch; 14 agents, Stage 13 (one case added, not run) and pull requests have no live run | Medium | Owner decision (budget) | paid | plan in `08-LIVE-EVALUATION-REPORT.md` |
| RR9 | A Verify line weak from the start (`shell true` at Stage 06) | Medium | Design limit | the CLI cannot judge a check's meaning | code review; the new check-swap guard covers later changes only |
| RR10 | A plain commit or a script moves the base branch locally | Medium | Operational | the guard reads commands only | host protection for the shared copy |
| RR11 | A weak passphrase is guessable offline from the store | Low | Human process | PBKDF2 slows, cannot stop | a long passphrase |
| RR12 | Two processes creating ids in one millisecond order by chance | Low | Accepted | genuinely concurrent | none needed |
| RR13 | `fcntl` locks are a no-op off POSIX | Low | Accepted | stdlib only | not a supported platform today |

Nothing found was hidden or downgraded. Every High row needs the owner (03, decision register).
