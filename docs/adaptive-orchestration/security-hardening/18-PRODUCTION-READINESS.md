# 18 — Production readiness (branch `fix/supervised-readiness`)

Target: supervised AI-assisted delivery with human-authorized releases. Evidence: 12–17, 16 for live
evaluation, 07 for tests.

| Deployment model | Verdict | Why |
|---|---|---|
| Local development | CONDITIONAL | Suite green on 3.10 and 3.13; `validate.sh` 0 findings. Condition: a Python 3.10+ `python3` first on PATH, because the hooks run it (on the owner's machine today it is 3.9.6; `doctor` says NOT READY). |
| Supervised AI development | CONDITIONAL | Human-only actions need the passphrase; Verify-line changes, releases and the base branch are guarded; `doctor` reports readiness. Conditions: a human enrolls before any agent runs on each machine and repository, `doctor` READY, work merges through pull requests with CI. |
| Human-authorized releases | CONDITIONAL | `release record` reruns the gate and refuses any change of the release state during the prompt (14). Conditions: enrollment came first, `human audit` passes before each release, the release is tagged and deployed with the human's own credentials. |
| Same-user malicious-agent resistance | NOT READY | A script running as the user can write a consistent history (`RELEASE_READY`), and in a repository nobody enrolled in first, a self-enrolled human whose `RELEASED` passes the audit (13, rows 3 and 10). Needs a separate OS user (03, Option B). |
| Unattended execution | NOT READY | Same reason; no human reviews and records releases. |
| Client production use | CONDITIONAL | Only in supervised mode, with every line of `docs/security/PRODUCTION-READINESS-CHECKLIST.md` ticked: the client repository's base branch protected on its git host, human-first enrollment, audit before release. The private nu-sdlc repository itself has no host protection (17). |

What is not claimed: that local delivery state is proof, that an enrollment identifies a person, that
the guard stops a script, or that same-user forgery is impossible.
