#!/usr/bin/env bash
# Install `nu-sdlc` globally on this machine (macOS / Linux), from this checkout.
#
#   git clone https://github.com/Fayaz-Deen/ADLC.git ~/nu-sdlc   # or wherever
#   ~/nu-sdlc/scripts/install-global.sh
#
# Afterwards, from ANY directory:  nu-sdlc init --product <name>   |   nu-sdlc status   |   nu-sdlc next ...
#
# What it does: an *editable* install (the checkout stays the source of truth, `git pull` updates
# the tool in place), via pipx if present, else pip --user; puts the `nu-sdlc` command on PATH; sets
# NU_SDLC_ASSETS so `nu-sdlc init` finds agents/ and skills/ even from a non-editable install; verifies.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RC="${HOME}/.zshrc"; [ -n "${BASH_VERSION:-}" ] && [ "$(basename "${SHELL:-}")" = "bash" ] && RC="${HOME}/.bashrc"

say(){ printf '\033[1m==> %s\033[0m\n' "$*"; }
need_py(){ "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; }

PY=""; for c in python3 python3.13 python3.12 python3.11 python3.10; do command -v "$c" >/dev/null && need_py "$c" && { PY="$(command -v "$c")"; break; }; done
[ -n "$PY" ] || { echo "nu-sdlc needs Python 3.10+ (none found on PATH). On macOS: brew install python@3.12"; exit 1; }
say "python: $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"

BIN=""
editable_ok(){ "$1" -c "import nu_sdlc.cli as c,os,sys; sys.exit(0 if os.path.realpath(c.__file__).startswith(os.path.realpath('$REPO')) else 1)" 2>/dev/null; }
PIPX_FAILED=""
if command -v pipx >/dev/null; then
  say "installing with pipx (editable)"
  pipx uninstall nu-sdlc >/dev/null 2>&1 || true
  pipx install --editable "$REPO" >/dev/null
  BIN="$(pipx environment --value PIPX_BIN_DIR 2>/dev/null || echo "$HOME/.local/bin")"
  VENV_PY="$(pipx environment --value PIPX_HOME 2>/dev/null || echo "$HOME/.local/pipx")/venvs/nu-sdlc/bin/python"
  if ! editable_ok "$VENV_PY"; then
    # an old setuptools in the venv cannot do a PEP 660 editable install and pip silently copies the package instead
    echo "  first install was not editable (old setuptools in venv); upgrading and reinstalling"
    pipx runpip nu-sdlc install -q -U "pip>=23" "setuptools>=64" >/dev/null 2>&1 || true
    pipx runpip nu-sdlc uninstall -q -y nu-sdlc >/dev/null 2>&1 || true
    pipx runpip nu-sdlc install -q -e "$REPO" >/dev/null 2>&1 || true
    editable_ok "$VENV_PY" || { echo "  still not editable; falling back to pip --user"; pipx uninstall nu-sdlc >/dev/null 2>&1 || true; PIPX_FAILED=1; }
  fi
fi
if ! command -v pipx >/dev/null || [ -n "${PIPX_FAILED:-}" ]; then
  say "installing with pip --user (editable)"
  if ! "$PY" -m pip install --user --editable "$REPO" -q 2>/tmp/nu-pip.err; then
    if grep -q "externally-managed" /tmp/nu-pip.err; then
      "$PY" -m pip install --user --editable "$REPO" -q --break-system-packages   # Homebrew/PEP 668 python: user site only, no system files touched
    else cat /tmp/nu-pip.err; exit 1; fi
  fi
  BIN="$("$PY" -c 'import site,sys; print(site.USER_BASE)')/bin"
  editable_ok "$PY" || { echo "  pip --user install is not editable either (setuptools too old?). Try: $PY -m pip install --user -U 'setuptools>=64' && re-run."; exit 1; }
fi

ensure_line(){ grep -qsF -- "$1" "$RC" || { printf '\n# nu-sdlc (ADLC) -- added by scripts/install-global.sh\n%s\n' "$1" >> "$RC"; echo "  added to $RC: $1"; }; }
say "shell setup ($RC)"
case ":$PATH:" in *":$BIN:"*) echo "  $BIN already on PATH";; *) ensure_line "export PATH=\"$BIN:\$PATH\"";; esac
ensure_line "export NU_SDLC_ASSETS=\"$REPO\""
export PATH="$BIN:$PATH" NU_SDLC_ASSETS="$REPO"

say "verifying"
command -v nu-sdlc >/dev/null || { echo "nu-sdlc not on PATH even after install; open a new terminal and re-run, or check $BIN"; exit 1; }
nu-sdlc --help >/dev/null && echo "  nu-sdlc --help: ok ($(command -v nu-sdlc))"
T="$(mktemp -d)"; ( cd "$T" && nu-sdlc init --product smoke >/dev/null && [ "$(ls .claude/agents | wc -l | tr -d ' ')" = "28" ] ) && echo "  nu-sdlc init from another directory: ok (28 agents installed)" || { echo "  nu-sdlc init smoke test FAILED"; exit 1; }
rm -rf "$T"
say "making /nu-sdlc and the nu-* subagents visible in every repo (~/.claude)"
nu-sdlc install --user | grep -E '"(agents|skills|target)"' | sed 's/^/  /'
say "done. Open a new terminal (or: source $RC). In Claude Code, type / and you will see /nu-sdlc; in a product repo run:  nu-sdlc init --product <name>"
