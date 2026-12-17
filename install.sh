#!/usr/bin/env bash
# One-command installer for nu-sdlc.
#
# From a clone:                 ./install.sh
# Straight from GitHub (the repo is private, so through your GitHub login):
#   gh api repos/Fayaz-Deen/nu-sdlc/contents/install.sh -H 'Accept: application/vnd.github.raw' | bash
# Anyone, from the public mirror:
#   curl -fsSL https://raw.githubusercontent.com/Fayaz-Deen/nu-sdlc-public/main/install.sh | bash
# It clones the private repo when this machine can read it, else the public mirror
# (NU_SDLC_REPO_URL overrides both).
#
# Options:  --dir <path>   where to keep the checkout when not run from one (default ~/nu-sdlc)
#           --ref <name>   branch or tag to install (default main)
#           --update       pull the checkout first (fast-forward only), then reinstall
#           --dry-run      say what would happen and change nothing
#           --uninstall    remove the command and the shell lines this installer added
#
# It checks git and Python 3.10+, gets the checkout, then runs scripts/install-global.sh, which does
# an editable install, puts `nu-sdlc` on PATH, smoke-tests `nu-sdlc init` and copies the /nu-sdlc skill
# and the nu-* agents into ~/.claude. It never asks for a password, never uses sudo, never enrolls a
# human and never touches a product repo: `nu-sdlc init` and `nu-sdlc human enroll` stay yours to run.
set -euo pipefail

PRIVATE_URL="https://github.com/Fayaz-Deen/nu-sdlc.git"
PUBLIC_URL="https://github.com/Fayaz-Deen/nu-sdlc-public.git"
REPO_URL="${NU_SDLC_REPO_URL:-}"
DIR="${NU_SDLC_DIR:-$HOME/nu-sdlc}"
REF=""; UPDATE=""; DRY=""; UNINSTALL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) DIR="${2:?--dir needs a path}"; shift 2;;
    --ref) REF="${2-}"; [ -n "$REF" ] || { echo "--ref must be a plain branch or tag name" >&2; exit 2; }
           shift 2;;
    --update) UPDATE=1; shift;;
    --dry-run) DRY=1; shift;;
    --uninstall) UNINSTALL=1; shift;;
    -h|--help) sed -n '2,21p' "${BASH_SOURCE[0]:-/dev/null}" 2>/dev/null || true; exit 0;;
    *) echo "unknown option: $1 (try --help)" >&2; exit 2;;
  esac
done
case "${REF-x}" in *[!A-Za-z0-9._/-]*|-*) echo "--ref must be a plain branch or tag name" >&2; exit 2;; esac

say(){ printf '\033[1m==> %s\033[0m\n' "$*"; }
run(){ if [ -n "$DRY" ]; then echo "  would run: $*"; else "$@"; fi; }
is_checkout(){ [ -f "$1/pyproject.toml" ] && [ -f "$1/nu_sdlc/cli.py" ] && [ -x "$1/scripts/install-global.sh" ]; }

if [ -n "$UNINSTALL" ]; then
  say "uninstalling the nu-sdlc command"
  if command -v pipx >/dev/null && pipx list 2>/dev/null | grep -q 'package nu-sdlc'; then run pipx uninstall nu-sdlc; fi
  for py in python3 python3.13 python3.12 python3.11 python3.10; do
    command -v "$py" >/dev/null && "$py" -m pip show nu-sdlc >/dev/null 2>&1 || continue
    # a Homebrew (PEP 668) python refuses plain pip; the package lives in the user site only
    run "$py" -m pip uninstall -q -y nu-sdlc 2>/dev/null || run "$py" -m pip uninstall -q -y --break-system-packages nu-sdlc
    break
  done
  for rc in "$HOME/.zshrc" "$HOME/.bashrc"; do
    [ -f "$rc" ] && grep -q '# nu-sdlc -- added by scripts/install-global.sh' "$rc" || continue
    say "removing the lines install-global.sh added to $rc (a copy is kept as $rc.nu-sdlc.bak)"
    if [ -z "$DRY" ]; then
      cp "$rc" "$rc.nu-sdlc.bak"
      awk 'skip{skip=0; next} /^# nu-sdlc -- added by scripts\/install-global.sh$/{skip=1; next} {print}' \
        "$rc.nu-sdlc.bak" > "$rc"
    else echo "  would edit $rc"; fi
  done
  echo "  kept: the checkout, ~/.claude/{skills,agents} copies and every product repo's nu-sdlc/ state."
  echo "  Remove ~/.claude/skills/nu-* and ~/.claude/agents/nu-*.md yourself if you want them gone."
  exit 0
fi

say "checking prerequisites"
command -v git >/dev/null || { echo "git is needed (macOS: xcode-select --install)"; exit 1; }
PY=""; for c in python3 python3.13 python3.12 python3.11 python3.10; do
  command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null \
    && { PY="$(command -v "$c")"; break; }
done
[ -n "$PY" ] || { echo "Python 3.10 or newer is needed (macOS: brew install python@3.12)"; exit 1; }
echo "  git $(git --version | awk '{print $3}'), python $("$PY" -c 'import sys; print(sys.version.split()[0])')"
command -v claude >/dev/null || echo "  note: Claude Code (claude) is not on PATH; the CLI installs anyway, the pipeline needs it"

# 1. the checkout: this one when the script runs from it, else --dir (cloned or updated)
HERE=""; src="${BASH_SOURCE[0]:-}"
if [ -n "$src" ] && [ -f "$src" ]; then HERE="$(cd "$(dirname "$src")" && pwd)"; fi
if [ -n "$HERE" ] && is_checkout "$HERE"; then
  REPO="$HERE"; say "installing from this checkout: $REPO"
elif is_checkout "$DIR"; then
  REPO="$DIR"; say "using the existing checkout: $REPO"
  [ -n "$UPDATE" ] || echo "  (add --update to pull it first)"
elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
  echo "$DIR exists and is not a nu-sdlc checkout; choose another with --dir" >&2; exit 1
else
  if [ -z "$REPO_URL" ]; then
    # the private repo when this machine can read it (no prompt: GIT_TERMINAL_PROMPT=0), else the public mirror
    if GIT_TERMINAL_PROMPT=0 git ls-remote --heads "$PRIVATE_URL" >/dev/null 2>&1; then REPO_URL="$PRIVATE_URL"
    else REPO_URL="$PUBLIC_URL"; fi
  fi
  REPO="$DIR"; say "cloning $REPO_URL (${REF:-main}) into $REPO"
  run git clone --quiet --branch "${REF:-main}" "$REPO_URL" "$REPO"
fi
if [ -n "$UPDATE" ]; then
  # the branch the checkout is on, unless --ref names another
  [ -n "$REF" ] || REF="$(git -C "$REPO" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
  [ -n "$REF" ] || { echo "  the checkout is not on a branch; pass --ref <branch>" >&2; exit 1; }
  say "updating $REPO ($REF, fast-forward only)"
  if [ -n "$(git -C "$REPO" status --porcelain --untracked-files=no -- . ':(exclude)nu-sdlc')" ]; then
    echo "  the checkout has local changes; commit or stash them first" >&2; exit 1
  fi
  run git -C "$REPO" fetch --quiet origin "$REF"
  run git -C "$REPO" merge --ff-only --quiet FETCH_HEAD
fi

# 2. the install itself
say "installing the nu-sdlc command"
run "$REPO/scripts/install-global.sh"

cat <<EOF

Next steps
  1. Open a new terminal (or: source ~/.zshrc).
  2. In a product repo:      nu-sdlc init --product <name>
  3. Enroll yourself once:   nu-sdlc human enroll --name <you>     (asks for a passphrase; yours only)
  4. In Claude Code, type /nu-sdlc.
Update later with:  $REPO/install.sh --update        Remove with:  $REPO/install.sh --uninstall
EOF
