# 19 — Owner actions (only what needs you)

Ordered by importance. Everything else in the mission was done.

| # | Action | Why it needs you | Exact step | Time | If not done |
|---|---|---|---|---|---|
| 1 | Push the branch and open its pull request | The repository's own guard refuses `git push`, `gh pr create` and pull-request API calls from an agent session, by design | `git -C ~/nu-sdlc push -u origin fix/supervised-readiness`, then `gh pr create --repo Fayaz-Deen/nu-sdlc --base main --head fix/supervised-readiness --title "<title>" --body ""` | 2 min | The work stays on this machine; CI never runs on it |
| 2 | Enroll yourself, human first, on every machine and product repository | Only a human may hold the passphrase; an agent that runs first can enroll itself | In each product repo, in your terminal: `nu-sdlc human enroll --name <you>`, then `nu-sdlc human audit`, then `nu-sdlc doctor` (must say READY) | 3 min per repo | An agent can become "the human" and record releases that pass every check |
| 3 | Put Python 3.10+ first on PATH | The hooks run `python3` from PATH; yours is 3.9.6 | `export PATH="/opt/homebrew/bin:$PATH"` in your shell rc file; restart the Claude Code app | 2 min | `doctor` stays NOT READY; an unsupported interpreter runs the guard |
| 4 | Decide protection for the private repository | Plan change or visibility change is yours (billing, exposure) | GitHub Pro for the account, or move it into a paid organization, or make it public; then apply `github-ruleset-main.json` the same way as on the public repository | 5 min + billing | `main` of the private repository accepts direct and force pushes |
| 5 | Add a second reviewer, then require one approval | An author cannot approve their own pull request | Add a collaborator to `nu-sdlc-public`; set `required_approving_review_count` to 1 in ruleset 29160461 | 5 min | Pull requests are required, but nobody independent approves them |
| 6 | Review and merge the pull request | The merge is your decision; nothing was merged by an agent | Read the diff and 12–18; merge when CI is green | 30 min | The fixes do not reach `main` |
| 7 | Run the one case not run, if wanted | Paid; its cap (US$25) did not fit in what was left of the US$60 | `python3 evals/run.py --case start-to-preview` on the merged head | up to US$25 | The full one-request-to-preview path stays unverified live (16) |

The public mirror now takes changes through pull requests only (ruleset active): `git push public main`
is refused; push a branch to `public` and open a pull request there.
