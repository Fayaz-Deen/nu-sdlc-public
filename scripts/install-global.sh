#!/usr/bin/env bash
# Install `faylo` globally on this machine (macOS / Linux), from this checkout.
#
#   git clone https://github.com/Fayaz-Deen/ADLC.git ~/faylo-sdlc   # or wherever
#   ~/faylo-sdlc/scripts/install-global.sh
#
# Afterwards, from ANY directory:  faylo init --product <name>   |   faylo status   |   faylo next ...
#
# What it does: an *editable* install (the checkout stays the source of truth, `git pull` updates
# the tool in place), via pipx if present, else pip --user; puts the `faylo` command on PATH; sets
# FAYLO_ASSETS so `faylo init` finds agents/ and skills/ even from a non-editable install; verifies.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RC="${HOME}/.zshrc"; [ -n "${BASH_VERSION:-}" ] && [ "$(basename "${SHELL:-}")" = "bash" ] && RC="${HOME}/.bashrc"

say(){ printf '\033[1m==> %s\033[0m\n' "$*"; }
need_py(){ "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; }

PY=""; for c in python3 python3.13 python3.12 python3.11 python3.10; do command -v "$c" >/dev/null && need_py "$c" && { PY="$(command -v "$c")"; break; }; done
[ -n "$PY" ] || { echo "faylo needs Python 3.10+ (none found on PATH). On macOS: brew install python@3.12"; exit 1; }
say "python: $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"

BIN=""
if command -v pipx >/dev/null; then
  say "installing with pipx (editable)"
  pipx install --force --editable "$REPO" >/dev/null
  BIN="$(pipx environment --value PIPX_BIN_DIR 2>/dev/null || echo "$HOME/.local/bin")"
else
  say "installing with pip --user (editable)"
  if ! "$PY" -m pip install --user --editable "$REPO" -q 2>/tmp/faylo-pip.err; then
    if grep -q "externally-managed" /tmp/faylo-pip.err; then
      "$PY" -m pip install --user --editable "$REPO" -q --break-system-packages   # Homebrew/PEP 668 python: user site only, no system files touched
    else cat /tmp/faylo-pip.err; exit 1; fi
  fi
  BIN="$("$PY" -c 'import site,sys; print(site.USER_BASE)')/bin"
fi

ensure_line(){ grep -qsF -- "$1" "$RC" || { printf '\n# faylo (ADLC) -- added by scripts/install-global.sh\n%s\n' "$1" >> "$RC"; echo "  added to $RC: $1"; }; }
say "shell setup ($RC)"
case ":$PATH:" in *":$BIN:"*) echo "  $BIN already on PATH";; *) ensure_line "export PATH=\"$BIN:\$PATH\"";; esac
ensure_line "export FAYLO_ASSETS=\"$REPO\""
export PATH="$BIN:$PATH" FAYLO_ASSETS="$REPO"

say "verifying"
command -v faylo >/dev/null || { echo "faylo not on PATH even after install; open a new terminal and re-run, or check $BIN"; exit 1; }
faylo --help >/dev/null && echo "  faylo --help: ok ($(command -v faylo))"
T="$(mktemp -d)"; ( cd "$T" && faylo init --product smoke >/dev/null && [ "$(ls .claude/agents | wc -l | tr -d ' ')" = "28" ] ) && echo "  faylo init from another directory: ok (28 agents installed)" || { echo "  faylo init smoke test FAILED"; exit 1; }
rm -rf "$T"
say "done. Open a new terminal (or: source $RC), then in any product repo:  faylo init --product <name>"
