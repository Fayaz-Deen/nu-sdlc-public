# Deployment and CI evidence (readiness D3, D4)

Date: 2026-12-11. Labels: **[fact]** checked in code, tests or a dated record in this repo;
**[recorded]** stated in an earlier dated document or the owner's notes, not re-checked here;
**[assumption]** believed, not verified; **[open]** a question only the owner can close.

## 1. What is implemented

### D3: post-deploy evidence (`nu_sdlc/deploy.py`, `release smoke`, `release state`)

nu-sdlc still deploys and reverts nothing. After a human deploys a recorded release,
`nu-sdlc release smoke --tag <v> --env <name>` now:

| Part | Behaviour |
|---|---|
| Environment class | Profile key `release.environments`, a JSON object name -> `local-sim`, `test`, `staging` or `production`, set by a human with `profile set` (passphrase). Once set, an unknown name is refused before anything runs. Unset, a name is accepted as `unclassified` (old repos keep working) and such a record never verifies anything. |
| Version probe | `release.version_probe`: a command that prints exactly one full commit (40 or 64 lower-case hex) and then, optionally, one `sha256:<64 hex>`, separated by white space, and nothing else. Any other output (two commits, an abbreviated commit, text around it, a second digest) fails the record as `probe-failed`: the output is never searched for a match. A commit other than the release's (compared in full) fails it as `wrong-commit`; a digest other than the release's SBOM on record fails it as `wrong-artifact`. A digest with no SBOM on record for the tag is recorded as `artifact=unverified`, never as the digest. |
| Health | `release.health`: its exit status is recorded apart as `health=ok\|failed`. |
| Record | One ledger event under the reserved name `nu-sdlc` (which `nu-sdlc log` refuses), strict regex `deploy._NEW`: result, tag, env, class, release commit, deployed commit, artifact, health, reason, sha256 of the smoke command (never its text), start time (the event `ts` is the end), `invoker=` (the `USER` variable: a label, **not** an identity), and a failure tail of at most 240 printable characters, last in the note so it cannot change how the fields before it parse. |
| Staleness | `release.max_age_hours` (default 24). A record older than that, or for a release that is not the base tip, is `stale`. |
| Lifecycle | `release state` -> `post_deploy.environments` (per environment: `verified`, `unverified`, `failed`, `stale`, `missing`, with why) and `post_deploy.by_class` (each class shows its worst environment; `deployed_and_verified` only when all its environments are verified). A class only ever shows environments of that class: test evidence is never shown as production. |
| Kept | RELEASED -> RELEASE_FAILED on the tip's latest failed smoke (a `wrong-commit` record is a failure too), the hotfix-only hold, its lift by a passing smoke or an authorized rollback, rollback verification. Old `post-deploy smoke ok\|failed <tag> env=<e> commit=<sha>` notes still parse, as unclassified and unprobed. |

"Deployed and verified" in an environment = the latest record is for the base tip, younger than
the max age, passed, health not failed, the environment classified as it was when the check ran,
and the probe saw the release's commit.

### D4: remote CI and enforcement (`nu_sdlc/ci.py`, `pr sync`)

| Part | Behaviour |
|---|---|
| Sources | Commit statuses from `gh pr view --json statusCheckRollup` (the same call reads `headRefOid` and `baseRefName`); check runs from `gh api repos/{owner}/{repo}/commits/{head}/check-runs?per_page=100`, then `&page=2` and on until `total_count` is read, which names the GitHub App of each run (slug and id). At most 1000 runs (`ci.MAX_RUNS`): more is `unavailable`, reason `too-many`, after one page; a page that fails or comes back short is `unavailable`, never a partial pass. |
| Per check | kind (`run` or `status`), name, app slug (runs), result (conclusion, or status while running), completed/started time, run id, trust (`trusted`, `untrusted`, `stale`). |
| Trust | A check run counts only from an app in config `pr_ci_apps` (default `["github-actions"]`). A status counts only when config `pr_ci_statuses` lists its context (default none). Both are config.json policy: a hand edit fails the gate until a human runs `profile accept`. A check that does not count can fail CI, never pass it. |
| States | `passing`, `failed`, `pending`, `cancelled`, `missing`, `unavailable` (no network, 5xx, 404, unreadable or truncated answer), `stale` (runs for another commit only), `untrusted` (checks exist, none counted), `auth-failed` (HTTP 401/403). An unreadable provider is never `missing`. A re-run replaces the run it repeats. |
| Enforcement | At the merge, `pr sync` reads `rules/branches/{base}` and `branches/{base}/protection` for the pull request's own base branch (`baseRefName`; the profile's `base_branch` only when `gh` names none; a name that is not a plain branch name is not read) and logs `ci-protection state=… branch=<b> from=<pr\|profile> …`. A required check that names an app (ruleset `integration_id`, classic `checks[].app_id`) is met only by a counted run of that app; a counted check of the same name from another app, or of unknown app, makes the record `untrusted`, reason `app-mismatch`. Otherwise: `enforced` only when a configuration was read, lists required checks, and lists every counted check the CI record relies on; `partial` when it lists some; `none` only when both reads succeeded and require nothing; otherwise `plan-limited` (HTTP 403 "Upgrade to GitHub Pro…"), `auth-failed`, `unreadable` (with the HTTP code) or `unavailable`. Config `pr_ci_enforcement`: `report` (default, records only) or `required` (Done also needs `enforced`). |
| Gate | `ci_problem` keeps its rules (`pr_ci` absent: no check; `allow-none`: passing or missing; otherwise passing) and refuses every new state with the checks named. Old `ci=green\|red\|pending\|none` notes still parse as passing, failed, pending, missing. |

## 2. Four kinds of evidence, and why each is separate

| Evidence | Who produces it | What it proves | What it cannot prove |
|---|---|---|---|
| Local test results (`verify run`, the floor, `gate --release`, `scripts/validate.sh`) | the CLI on this machine, as this OS user | the code at a commit passed its checks here | that anyone else saw it; under one OS user a script can write the same records (Option A in 03-TRUST-BOUNDARY-DECISION) |
| Remote CI execution (check runs) | the git host, a GitHub App | an independent runner ran the checks on that commit | that the merge was blocked without them; anyone with a write token can post a *status*, and anyone who can push a workflow can make `github-actions` runs |
| Server-side enforcement (rulesets, protection) | the host's configuration | the host refuses a merge without the named checks, whoever holds the local token | that the checks themselves are meaningful, or that local delivery state is true |
| Deployment health (smoke, probe, health) | commands a human set, run by the CLI against a named environment | the environment answered, ran the release's commit, and passed the checks at that time | that it still does now (staleness), or anything the probe command does not really check |

Each answers a different question, so one never stands in for another: green local tests are not
remote CI, green CI is not enforcement, and none of them says the deployment runs the release.

## 3. CI without paying

- **[recorded]** GitHub Actions on the private `Fayaz-Deen/nu-sdlc` is blocked by billing since
  2026-12-11 (jobs end with 0 steps); the owner will not pay. The merge gate is a local
  `scripts/validate.sh` run.
- **[fact, GitHub's published plans; assumption that nothing changed]** On public repositories,
  GitHub-hosted Actions minutes are free and rulesets / branch protection are available on the Free
  plan. On a private repository of a Free user account, rulesets and branch protection return HTTP
  403 "Upgrade to GitHub Pro or make this repository public" ([recorded] in
  security-hardening/17, 2026-12-09).
- **[recorded]** The public mirror `Fayaz-Deen/nu-sdlc-public` exists and has ruleset 29160461 on
  `main` requiring `test (3.10)` and `test (3.13)` (17, read back 2026-12-09). Not re-read here.
- **Options that cost nothing:** run CI on the public mirror (free minutes; its ruleset is the
  server-side enforcement); keep `validate.sh` as the gate for the private repo; or a self-hosted
  runner.
- **Self-hosted runner trust issues:** the runner is a machine of the owner's that executes workflow
  code. (1) Isolation: jobs share the host unless each runs in a fresh VM or container; a job can
  leave files or processes that change the next job's result. (2) Credentials: the runner holds a
  registration token and sees the job's `GITHUB_TOKEN` and any secrets; anything else on the host
  (the owner's `gh` login, SSH keys, the nu-sdlc human store) is reachable by job code. (3) Untrusted
  pull-request code: on a public repository a fork's pull request can run on the runner; GitHub
  advises against self-hosted runners for public repositories. (4) Artifact integrity: results and
  artifacts are only as trustworthy as the host; a compromised runner reports green.
  **[open]** whether a billing lock also blocks self-hosted jobs on the private repository.
- **[open, found here]** `.github/workflows/ci.yml` tests only Python 3.13 on a pull request, while
  the public ruleset requires `test (3.10)` and `test (3.13)`. If the mirror runs the same workflow,
  `test (3.10)` never reports on a pull request and every merge waits on it. The owner checks the
  mirror's workflow.

## 4. What still needs the owner

Nothing in this change ran against GitHub or a real environment: the agent's guard refuses `gh api`
and `gh pr`, and there is no deployment here. `nu_sdlc/tests/fixtures/gh_ci.json` is shaped after
GitHub's documented answers, not captured. Run the steps below in a terminal, in order, not
through an agent. `[human]` marks a command that asks for the passphrase. `--paginate --slurp`
needs gh 2.48 or later (`gh --version`).

**Step 0. Names.** Edit the first line, then paste the rest as is.

```sh
O=<your-github-user>
R=nu-sdlc-scratch                                   # a new PUBLIC repository: Actions and rulesets are free
W=~/scratch/$R
L=~/nu-sdlc/nu_sdlc/tests/fixtures/gh_ci_live       # the tests load the capture from here
mkdir -p "$L"
cap() { n=$1; shift; "$@" > "$L/$n.out" 2> "$L/$n.err"; echo $? > "$L/$n.rc"; }
```

**Step 1. A public scratch repository whose CI passes or fails on demand.** The result follows the
repository variable `CI_RESULT`, so it changes without a new commit: the pull request's head must
stay the commit the verify floor passed on, or `pr sync` refuses before it looks at CI.

```sh
mkdir -p "$W/.github/workflows" && cd "$W" && git init -q -b main
cat > .github/workflows/ci.yml <<'YML'
name: ci
on: [pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: test "${{ vars.CI_RESULT }}" = pass
YML
git add . && git commit -qm "ci: pass or fail on the CI_RESULT variable"
gh repo create "$O/$R" --public --source . --push
gh variable set CI_RESULT --repo "$O/$R" --body fail
cat > /tmp/ruleset.json <<'JSON'
{"name": "require-test", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
 "rules": [{"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": false,
   "required_status_checks": [{"context": "test", "integration_id": 15368}]}}]}
JSON
gh api -X POST "repos/$O/$R/rulesets" --input /tmp/ruleset.json
```

`15368` is the GitHub Actions app id **[assumption, GitHub's docs]**; step 4's capture shows it as
`app.id` on the runs, and the live test fails if it differs.

**Step 2. One story to a pull request.**

```sh
cd "$W" && nu-sdlc init --product scratch
nu-sdlc profile set integration pr                  # [human]
# edit nu-sdlc/config.json: "pr_ci_enforcement": "required"  (init already wrote "pr_ci": "required")
nu-sdlc profile accept                              # [human]
```

In Claude Code in `$W`: `/nu-sdlc quick "add one line to README.md"` until the story is Verified.
Then:

```sh
S=<US-id>
nu-sdlc pr open "$S"                                # [human]
P=$(gh pr view --repo "$O/$R" --json url --jq .url)
```

**Step 3. The failing pull request.**

```sh
gh pr checks "$P" --watch                           # `test` fails
nu-sdlc pr sync "$S"
nu-sdlc history --artifact-id "$S" --agent nu-sdlc | grep 'ci='
gh pr merge "$P" --merge                            # must be refused by the host
```

Proves: a real failing run is read from the check-runs API with its app and recorded as
`ci=failed … run:test@github-actions=failure,…,trusted`; the host itself refuses the merge, whoever
holds the token. A failing pull request cannot be merged here, so "Done refused on failed CI" stays
proven by the unit tests only.

**Step 4. The passing pull request, and the capture.**

```sh
gh variable set CI_RESULT --repo "$O/$R" --body pass
gh run rerun "$(gh run list --repo "$O/$R" --workflow ci --limit 1 --json databaseId --jq '.[0].databaseId')"
gh pr checks "$P" --watch                           # `test` passes
SHA=$(gh pr view "$P" --json headRefOid --jq .headRefOid)
cap pr-view gh pr view "$P" --json state,url,reviewDecision,reviews,comments,headRefOid,baseRefName,statusCheckRollup
cap check-runs gh api "repos/$O/$R/commits/$SHA/check-runs?per_page=100" --paginate --slurp
cap rules gh api "repos/$O/$R/rules/branches/main"
cap protection gh api "repos/$O/$R/branches/main/protection"
gh pr merge "$P" --merge
nu-sdlc pr sync "$S"                                # action done
nu-sdlc history --artifact-id "$S" --agent nu-sdlc | grep -E 'ci=|ci-protection'
```

Proves: a re-run replaces the failed run; `ci=passing` on the merged head; `ci-protection
state=enforced branch=main from=pr` (the base branch came from the pull request, and the ruleset's
`integration_id` matched the run's app); with `pr_ci_enforcement: required` the story reached Done.

**Step 5. A real protection read on the private repository.**

```sh
cap rules-private gh api repos/Fayaz-Deen/nu-sdlc/rules/branches/main
cap protection-private gh api repos/Fayaz-Deen/nu-sdlc/branches/main/protection
cat "$L/rules-private.err" "$L/protection-private.err"
```

Proves: the Free-plan answer on a private repository is the 403 text `ci.py` names `plan-limited`.

**Step 6. The tests on the capture.**

```sh
cd ~/nu-sdlc && python -m pytest -q nu_sdlc/tests/test_pr_ci.py -k live -rs
```

Expect 2 passed, none skipped. Proves: the fixtures' shape matches what GitHub really answers
(check-runs pages with `app.id`, the ruleset's `integration_id`, `baseRefName`, and
`statusCheckRollup` items without an app). Read the files in `$L` before committing them: they
hold the scratch repository's names, no token.

**Step 7. A real `release smoke` against a local static deployment, class `test`.** In `$W`, after
step 4 left the story Done:

```sh
cd "$W" && git checkout -q main && git pull -q
nu-sdlc release state                               # must say RELEASE_READY; else it names what is missing
nu-sdlc release record --tag v0.1.0                 # [human]
C=$(git rev-parse HEAD)                             # the commit v0.1.0 recorded
D=$(mktemp -d) && git archive HEAD | tar -x -C "$D" && echo "$C" > "$D/version"
python3 -m http.server 8787 --bind 127.0.0.1 --directory "$D" > /dev/null 2>&1 & SRV=$!
nu-sdlc profile set release.environments '{"local": "test"}'                          # [human]
nu-sdlc profile set release.smoke 'curl -fsS -o /dev/null http://127.0.0.1:8787/'     # [human]
nu-sdlc profile set release.health 'curl -fsS -o /dev/null http://127.0.0.1:8787/version'  # [human]
nu-sdlc profile set release.version_probe 'curl -fsS http://127.0.0.1:8787/version'   # [human]
nu-sdlc release smoke --tag v0.1.0 --env local      # a: ok, class test, deployed = $C
nu-sdlc release state                               # by_class.test verified; by_class.production missing
echo "$C $C" > "$D/version"
nu-sdlc release smoke --tag v0.1.0 --env local      # b: failed, reason probe-failed (non-hotfix work is held)
printf '%s sha256:%s\n' "$C" "$(shasum -a 256 README.md | cut -c1-64)" > "$D/version"
nu-sdlc release smoke --tag v0.1.0 --env local      # c: ok, artifact=unverified (no SBOM recorded); lifts the hold
kill "$SRV"
```

Proves: (a) the probe reads a real HTTP answer and binds the record to the release commit, and test
evidence is never shown as production; (b) ambiguous probe output fails instead of matching; (c) a
digest with nothing on record to compare with is never recorded as verified, and a passing smoke
lifts the hold. Never point `release.environments` at a production name for this run.

## 5. Known limits (not fixed here)

- Same-user forgery: every record above is a ledger line a script running as this user can write
  (Option A). The reserved name stops `nu-sdlc log`, not a direct write; the ledger chain and
  `human audit` are what detect it.
- The probe, health and smoke commands are trusted as the human wrote them; nu-sdlc cannot tell a
  probe that checks nothing (`echo $NU_SDLC_COMMIT`) from a real one.
- The only artifact identity on record is the SBOM's sha256; there is no container-image digest
  record to compare a deployed image with. An `artifact=unverified` record does not keep the digest
  the probe printed.
- Check runs: at most 1000 per commit (`ci.MAX_RUNS`); more is `unavailable`, reason `too-many`.
  Pages are read one after another, so runs that change between two reads can come back short
  (`truncated`); a sync run again reads them anew.
- App identity is compared only at the merge, against the runs read in the same `pr sync`; the CI
  note itself records the app's slug, not its id. A required commit status (not a check run) that
  names an app is always `app-mismatch`: a status does not say which app posted it.
- A `github-actions` run proves a workflow ran, not which workflow file: anyone who can push a
  workflow to the repository can make one.

### Owner decision: does a non-production smoke failure hold work?

**[open]** Today a failing `release smoke` in any environment, `local-sim` and `test` included,
holds all non-hotfix work exactly like a production failure (`release.post_deploy_failure`, read
by `nu-sdlc next`). This change keeps that. The choice is a policy, so the owner makes it:

| Option | Effect | Risk |
|---|---|---|
| A. Keep: any class holds (today) | a broken test deploy stops new work until fixed, rolled back or a hotfix | step 7b above, or any flaky local check, stops the whole queue |
| B. Only `staging` and `production` hold | local and test failures are recorded and shown, never block | a release broken in test can go on to staging unnoticed by `next` |
| C. Only `production` holds | the narrowest hold | staging failures do not stop work either |
| D. A human-set key, e.g. `release.hold_classes` (default all four) | each repo chooses; today's behaviour is the default | one more policy key to keep under `profile accept` |

**[fact, found here]** The hold reads only the latest smoke record across all environments, so the
reverse also holds today: a passing smoke in `test` lifts a hold that a `production` failure set.
Whichever option the owner picks, the lift should be decided per environment (or per class) too.
