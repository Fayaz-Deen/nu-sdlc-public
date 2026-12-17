#!/usr/bin/env bash
# New-user install check, run inside a throwaway container as a fresh non-root user.
# The checkout is mounted read-only at /src; the user clones it and installs from scratch.
#   docker run --rm -v "$PWD":/src:ro python:3.13-bookworm bash /src/scripts/new-user-check.sh
set -euo pipefail
command -v git >/dev/null || { echo 'needs an image with git (python:<v>-bookworm)'; exit 1; }
useradd -m newuser
su - newuser -s /bin/bash -c '
set -euo pipefail
git config --global user.name "New User"; git config --global user.email new@example.com
git config --global init.defaultBranch main
git config --global --add safe.directory /src
git clone -q /src ~/nu-sdlc
SHELL=/bin/bash bash ~/nu-sdlc/install.sh </dev/null 2>&1 | sed "s/^/  [install] /"
export PATH="$HOME/.local/bin:$PATH" NU_SDLC_ASSETS="$HOME/nu-sdlc"
echo "--- command:"; command -v nu-sdlc
mkdir -p ~/shop && cd ~/shop && git init -q && printf "# Shop\n\nOur own rules.\n" > AGENTS.md && echo "print(1)" > app.py && git add -A && git commit -qm init
echo "--- init:"; nu-sdlc init --product shop --agents-md | tail -3
echo "--- AGENTS.md kept own text:"; head -3 AGENTS.md; grep -c "nu-sdlc:begin" AGENTS.md
echo "--- agents installed:"; ls .claude/agents | wc -l
git add -A && git commit -qm "Adopt nu-sdlc"
echo "--- status:"; nu-sdlc status 2>&1 | head -5
echo "--- adopt existing code:"; nu-sdlc adopt --product shop 2>&1 | tail -3
echo "--- gate:"; nu-sdlc gate 2>&1 | tail -3
echo "--- re-run init is a no-op on AGENTS.md:"; sha=$(sha256sum AGENTS.md); nu-sdlc install --agents-md >/dev/null; [ "$sha" = "$(sha256sum AGENTS.md)" ] && echo unchanged
echo "--- remove block:"; nu-sdlc install --remove-agents-md; cat AGENTS.md
echo NEW_USER_OK
'
