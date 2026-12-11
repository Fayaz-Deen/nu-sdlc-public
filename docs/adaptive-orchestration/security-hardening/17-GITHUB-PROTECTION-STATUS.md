# 17 — GitHub protection status (2026-12-09)

## `Fayaz-Deen/nu-sdlc-public` — protected

Ruleset `main: pull requests and checks only` (id 29160461), created from `github-ruleset-main.json`
with `gh api -X POST repos/Fayaz-Deen/nu-sdlc-public/rulesets`, enforcement `active`, no bypass actors.
Effective rules on `main`, read back with `gh api repos/Fayaz-Deen/nu-sdlc-public/rules/branches/main`:

| Rule | Setting |
|---|---|
| `deletion` | branch deletion blocked |
| `non_fast_forward` | force-push blocked |
| `pull_request` | required; approvals required: 0; stale approvals dismissed on push; review threads must be resolved |
| `required_status_checks` | `test (3.10)` and `test (3.13)`, strict (branch up to date) |

Not verified by a real push: a direct `git push` to `main` was not attempted (the agent's guard blocks
pushes, and a test push would change the public repository). The rules above are GitHub's own read-back.

**Approvals: 0, deliberately.** The repository has one collaborator (`Fayaz-Deen`). GitHub never counts
an author's approval of their own pull request, so 1 required approval with no bypass would block every
merge. Independent approval needs a second reviewer: add one, then raise
`required_approving_review_count` to 1. Until then the rule is "every change through a pull request
with green CI", not "reviewed by a second person".

**Consequence for the mirror.** `git push public main` is now refused; the public repository takes
changes through pull requests.

## `Fayaz-Deen/nu-sdlc` — not protected, and cannot be on its plan

- `gh api repos/Fayaz-Deen/nu-sdlc/rulesets` and `.../branches/main/protection`: HTTP 403 "Upgrade to
  GitHub Pro or make this repository public to enable this feature".
- Owner: a user account (not an organization); plan: `free`.
- No free equivalent exists: GitHub Free offers protected branches and rulesets for public
  repositories only; required status checks, blocked force-push and required pull requests are the
  same paid features. A local `pre-push` hook is not equivalent (it lives on each machine and anyone
  can skip it).
- Options, none taken: GitHub Pro for the account (paid, per month); move the repository into an
  organization on a paid plan; make it public (it then takes the public ruleset). Each is the owner's
  decision (19).
- Until then: the private repository's `main` is protected only by process (pull requests by habit,
  CI on every push and pull request). Do not describe it as protected.
