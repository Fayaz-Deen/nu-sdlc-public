#!/usr/bin/env bash
# Owner batch B4 (and, with --with-smoke, B5): real remote CI, branch protection and deployment evidence.
#
# Run this YOURSELF in a terminal, never through an agent: it creates a PUBLIC GitHub repository, pushes,
# opens and merges a pull request, and asks for your nu-sdlc passphrase at the human-only steps. It
# follows docs/audit-100-readiness/deployment-ci.md section 4, steps 0 to 7, and stops before each
# outward or human step so you can read what comes next.
#
#   bash scripts/owner-b4.sh <github-user> [--with-smoke]
#
# Needs: gh 2.48+ logged in (gh auth status), uv, git. Writes the captures to
# nu_sdlc/tests/fixtures/gh_ci_live/ (read them before committing: they hold the scratch repo's names).
set -euo pipefail

O="${1:?usage: bash scripts/owner-b4.sh <github-user> [--with-smoke]}"
SMOKE="${2:-}"
R=nu-sdlc-scratch
W="$HOME/scratch/$R"
CHECKOUT="$HOME/nu-sdlc"
L="$CHECKOUT/nu_sdlc/tests/fixtures/gh_ci_live"
nu() { PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -m nu_sdlc "$@"; }
cap() { n=$1; shift; if "$@" > "$L/$n.out" 2> "$L/$n.err"; then echo 0; else echo $?; fi > "$L/$n.rc"; }   # one call, rc kept
ask() { printf '\n>>> %s [y/N] ' "$1"; read -r a < /dev/tty; [ "$a" = y ] || { echo "stopped; nothing after this ran"; exit 1; }; }
step() { printf '\n== %s\n' "$1"; }

gh --version | head -1
# the active account must answer as $O (`gh auth status` fails when any other account or token is stale)
who=$(gh api user --jq .login 2>/dev/null || true)
[ "$who" = "$O" ] || { echo "gh answers as '${who:-nobody}', not $O: run 'gh auth switch -u $O' or 'gh auth login'"; exit 1; }
mkdir -p "$L"

step "Step 1. Public scratch repository $O/$R whose CI passes or fails on the CI_RESULT variable"
# safe to run again: an existing repository, folder, remote, variable or ruleset is reused
if gh repo view "$O/$R" >/dev/null 2>&1; then
  echo "$O/$R already exists; reusing it"
else
  ask "Create the PUBLIC repository github.com/$O/$R?"
  gh repo create "$O/$R" --public
fi
if [ ! -f "$W/.github/workflows/ci.yml" ]; then
  mkdir -p "$W/.github/workflows" && cd "$W" && { [ -d .git ] || git init -q -b main; }
  cat > .github/workflows/ci.yml <<'YML'
name: ci
on: [pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: test "${{ vars.CI_RESULT }}" = pass
YML
  git add .github && git commit -qm "ci: pass or fail on the CI_RESULT variable"
fi
cd "$W"
git remote remove origin 2>/dev/null || true
git remote add origin "https://github.com/$O/$R.git"
git push -q -u origin main
if gh api "repos/$O/$R/rulesets" --jq '.[].name' 2>/dev/null | grep -qx require-test; then
  echo "ruleset require-test already present"
else
  ruleset=$(mktemp)
  cat > "$ruleset" <<'JSON'
{"name": "require-test", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
 "rules": [{"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": false,
   "required_status_checks": [{"context": "test", "integration_id": 15368}]}}]}
JSON
  gh api -X POST "repos/$O/$R/rulesets" --input "$ruleset" > /dev/null && rm -f "$ruleset"
  echo "ruleset require-test created (check 'test' from app 15368, GitHub Actions)"
fi

step "Step 2. nu-sdlc in the scratch repo, one story to a pull request"
cd "$W"
[ -d nu-sdlc ] || nu init --product scratch
if ! PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
     "import sys; from pathlib import Path; from nu_sdlc import human; sys.exit(0 if human.enrolled(Path('.')) else 1)"; then
  echo "No human is enrolled here. Enroll now: the passphrase needs at least 12 characters."
  nu human enroll --name Fayaz
fi
if PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
     "import json,sys; c=json.load(open('nu-sdlc/config.json')); sys.exit(0 if c.get('integration')=='pr' and c.get('pr_ci_enforcement')=='required' else 1)"; then
  echo "profile already set (integration pr, pr_ci_enforcement required); skipping"
else
echo "Next: two human-only commands ask for your passphrase."
nu profile set integration pr
PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python - <<'PY'
import json, pathlib
p = pathlib.Path("nu-sdlc/config.json"); c = json.loads(p.read_text())
c["pr_ci_enforcement"] = "required"; c.setdefault("pr_ci", "required")
p.write_text(json.dumps(c, indent=2) + "\n")
PY
nu profile accept
fi
# the verify floor needs a test command; a scratch repo has none, so set a minimal one (human-only, passphrase)
if ! PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
     "import json,sys; c=json.load(open('nu-sdlc/config.json')); sys.exit(0 if (c.get('commands') or {}).get('test') else 1)"; then
  echo "Next: set the scratch repo's test command (asks your passphrase)."
  nu profile set commands.test "grep -q . README.md"
fi
# an async-review story needs sast and deps; this scratch repo has no code and no dependencies, so the owner
# switches both off here, visibly, with one `profile accept` (passphrase); never do this in a product repo
if ! PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
     "import json,sys; c=(json.load(open('nu-sdlc/config.json')).get('commands') or {}); sys.exit(0 if 'sast' in c and 'deps' in c else 1)"; then
  PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python - <<'PY'
import json, pathlib
p = pathlib.Path("nu-sdlc/config.json"); c = json.loads(p.read_text())
c.setdefault("commands", {}).update(sast=None, deps=None)
p.write_text(json.dumps(c, indent=2) + "\n")
PY
  echo "Next: accept sast and deps switched off for this scratch repo (asks your passphrase)."
  nu profile accept
fi
cat <<'TXT'

A Claude Code session takes one quick story to Verified here; this script waits for it. To run it by hand:
    /nu-sdlc quick "add one line to README.md"
and let it go until the story is Verified. Then come back here.
TXT
# no typing: wait (up to 2 hours) for a story in this repository to reach Verified, then use the newest one
find_verified() {
  PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
    "from pathlib import Path; from nu_sdlc import artifacts
s = sorted((a for a in artifacts.load_all(Path('.'), 'story') if a.status == 'Verified'), key=lambda a: a.path.stat().st_mtime)
print(s[-1].id if s else '')"
}
S=""
for _ in $(seq 1 240); do
  S=$(find_verified)
  [ -n "$S" ] && break
  echo "waiting for a Verified story in $W (the story session is working)..."; sleep 30
done
[ -n "$S" ] || { echo "no Verified story after 2 hours; run this script again when one is"; exit 1; }
echo "story: $S (Verified)"
# `pr open` needs the release gate passed on the story's own commit; it is not human-only, so run it here
B=$(PYTHONPATH="$CHECKOUT" uv run --quiet --no-project --python 3.13 python -c \
    "from pathlib import Path; from nu_sdlc import artifacts; print(artifacts.find(Path('.'), '$S').fields.get('Branch', ''))")
[ -n "$B" ] && git switch -q "$B"
nu gate --release --story "$S"
# an open PR for this branch is reused: no second `pr open`, no passphrase
P=$(gh pr view "$(git branch --show-current)" --repo "$O/$R" --json url --jq .url 2>/dev/null || true)
if [ -z "$P" ]; then
  nu pr open "$S"
  P=$(gh pr view "$(git branch --show-current)" --repo "$O/$R" --json url --jq .url)
fi
echo "pull request: $P"

step "Step 3. The failing pull request (CI_RESULT=fail)"
if nu history --artifact-id "$S" --agent nu-sdlc 2>/dev/null | grep -q 'ci=failed'; then
  echo "a failing CI result is already on record for $S; skipping (the merge refusal was shown then)"
else
  gh variable set CI_RESULT --repo "$O/$R" --body fail
  gh pr checks "$P" --watch || true
  nu pr sync "$S" || true
  nu history --artifact-id "$S" --agent nu-sdlc | grep 'ci=' || true
  echo "The host must refuse this merge:"
  gh pr merge "$P" --merge && echo "UNEXPECTED: the merge went through; the ruleset is not enforced" || echo "refused, as expected"
fi

step "Step 4. The passing pull request, and the capture"
gh variable set CI_RESULT --repo "$O/$R" --body pass
gh run rerun "$(gh run list --repo "$O/$R" --workflow ci --limit 1 --json databaseId --jq '.[0].databaseId')"
# right after a re-run request GitHub briefly reports no checks; wait (up to 5 min) until the new run is listed
for _ in $(seq 1 60); do
  n=$(gh pr checks "$P" --json name --jq length 2>/dev/null || echo 0)
  [ "${n:-0}" -gt 0 ] && break
  sleep 5
done
until gh pr checks "$P" --watch; do sleep 10; done      # fails while still the old (failed) result; loops until pass
SHA=$(gh pr view "$P" --json headRefOid --jq .headRefOid)
cap pr-view gh pr view "$P" --json state,url,reviewDecision,reviews,comments,headRefOid,baseRefName,statusCheckRollup
cap check-runs gh api "repos/$O/$R/commits/$SHA/check-runs?per_page=100" --paginate --slurp
cap rules gh api "repos/$O/$R/rules/branches/main"
cap protection gh api "repos/$O/$R/branches/main/protection"
ask "Merge $P (CI passed)?"
gh pr ready "$P" 2>/dev/null || true          # `nu-sdlc pr open` opens a draft; a draft cannot merge
gh pr merge "$P" --merge
nu pr sync "$S"
nu history --artifact-id "$S" --agent nu-sdlc | grep -E 'ci=|ci-protection' || true

step "Step 5. A real protection read on the private repository (expected: plan-limited 403)"
cap rules-private gh api repos/Fayaz-Deen/nu-sdlc/rules/branches/main
cap protection-private gh api repos/Fayaz-Deen/nu-sdlc/branches/main/protection
cat "$L/rules-private.err" "$L/protection-private.err" || true

step "Step 6. The live-capture tests (expected: 2 passed, none skipped)"
cd "$CHECKOUT"
env -u CLAUDECODE uv run --quiet --no-project --python 3.13 --with pytest python -m pytest -q -rs \
  nu_sdlc/tests/test_pr_ci.py -k live

if [ "$SMOKE" = "--with-smoke" ]; then
  step "Step 7. A real release smoke against a local static deployment, class test (B5)"
  cd "$W" && git checkout -q main && git pull -q
  nu release state
  echo "Next: human-only commands ask for your passphrase."
  nu release record --tag v0.1.0
  C=$(git rev-parse HEAD)
  D=$(mktemp -d) && git archive HEAD | tar -x -C "$D" && echo "$C" > "$D/version"
  python3 -m http.server 8787 --bind 127.0.0.1 --directory "$D" > /dev/null 2>&1 & SRV=$!
  trap 'kill "$SRV" 2>/dev/null || true' EXIT
  sleep 1
  nu profile set release.environments '{"local": "test"}'
  nu profile set release.smoke 'curl -fsS -o /dev/null http://127.0.0.1:8787/'
  nu profile set release.health 'curl -fsS -o /dev/null http://127.0.0.1:8787/version'
  nu profile set release.version_probe 'curl -fsS http://127.0.0.1:8787/version'
  nu release smoke --tag v0.1.0 --env local || true          # a: ok, class test, deployed = $C
  nu release state
  echo "$C $C" > "$D/version"
  nu release smoke --tag v0.1.0 --env local || true          # b: failed, probe-failed (holds non-hotfix work)
  printf '%s sha256:%s\n' "$C" "$(shasum -a 256 README.md | cut -c1-64)" > "$D/version"
  nu release smoke --tag v0.1.0 --env local || true          # c: ok, artifact=unverified; lifts the hold
fi

step "Done"
echo "Captures in $L (read them before committing). Tell the agent to rescore: D4 can then leave 'partial'."
