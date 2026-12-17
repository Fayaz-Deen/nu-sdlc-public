#!/usr/bin/env bash
# Runs the test suite on one (OS, Python) combination and prints one summary line, for
# docs/platform/RUNTIME-PLATFORM-EVIDENCE.md. Nothing is installed on the host.
#
#   scripts/platform-evidence.sh host  <python-version> [shards]   # a uv venv on this machine
#   scripts/platform-evidence.sh linux <python-version> [shards]   # python:<v>-slim-bookworm in docker
#
# Environment: OUT (results folder, default $TMPDIR/nu-sdlc-platform), TESTS (test files, default all).
# host: the cross-UID tests run when NU_SDLC_TEST_AGENT_USER and NU_SDLC_TEST_AGENT_PYTHON are set.
# linux: the container makes a second user `nu-agent` with a sudo rule, so they always run there; it
#   apt-installs git, sudo and make inside the container (the throwaway container only).
set -u; cd "$(dirname "$0")/.."
MODE=${1:?host or linux}; V=${2:?python version}; N=${3:-4}
OUT=${OUT:-${TMPDIR:-/tmp}/nu-sdlc-platform}/$MODE-py$V; rm -rf "$OUT"; mkdir -p "$OUT"
TESTS=${TESTS:-$(ls nu_sdlc/tests/test_*.py | tr '\n' ' ')}
COMMIT=$(git rev-parse HEAD); [ -z "$(git status --porcelain -- nu_sdlc scripts pyproject.toml)" ] || COMMIT="$COMMIT+dirty"

# shards: test files round-robin, one pytest per shard, one junit file each
SHARD='i=0; for f in $TESTS; do echo "$f" >> "$OUT/shard-$((i % N)).txt"; i=$((i+1)); done
for k in $(seq 0 $((N-1))); do ( env -u CLAUDECODE "$PY" -m pytest $(cat "$OUT/shard-$k.txt") -q -rfEs \
  -p no:cacheprovider --junitxml="$OUT/junit-$k.xml" > "$OUT/shard-$k.log" 2>&1 ) & done; wait'

if [ "$MODE" = host ]; then
  VENV=$OUT/venv; uv venv -q --python "$V" "$VENV" && uv pip install -q --python "$VENV/bin/python" -e . pytest \
    > "$OUT/install.log" 2>&1 || { cat "$OUT/install.log"; exit 1; }
  PY=$VENV/bin/python; export PATH="$VENV/bin:$PATH"
  { uname -srm; "$PY" -VV; git --version; echo "sh: $(ls -l /bin/sh | awk '{print $NF}')"; } > "$OUT/platform.txt"
  eval "$SHARD"
elif [ "$MODE" = linux ]; then
  IMAGE=python:$V-slim-bookworm; SRC=$(mktemp -d); git clone -q --no-hardlinks . "$SRC/repo" || exit 1
  # uncommitted and untracked (not ignored) files too, so a dirty run tests what is on disk
  git ls-files -z -co --exclude-standard | tar --null -T - -cf - | tar -xf - -C "$SRC/repo"
  docker image inspect "$IMAGE" --format '{{index .RepoDigests 0}}' > "$OUT/image.txt" || exit 1
  cat > "$SRC/run.sh" <<EOF
set -u; export DEBIAN_FRONTEND=noninteractive; mkdir -p /out
apt-get update -qq >/out/apt.log 2>&1 && apt-get install -y -qq --no-install-recommends git sudo make >>/out/apt.log 2>&1 || exit 1
useradd -m tester; useradd -m nu-agent; echo "tester ALL=(nu-agent) NOPASSWD: ALL" > /etc/sudoers.d/tester
chmod 440 /etc/sudoers.d/tester; chmod 777 /out; cp -a /src/repo /home/tester/repo; chown -R tester:tester /home/tester/repo
{ uname -srm; head -1 /etc/os-release; python3 -VV; git --version; echo "sh: \$(readlink -f /bin/sh)"; } > /out/platform.txt
chmod 666 /out/platform.txt
sudo -u tester -H env OUT=/out N=$N TESTS="$TESTS" NU_SDLC_TEST_AGENT_USER=nu-agent \
  NU_SDLC_TEST_AGENT_PYTHON=/usr/local/bin/python3 bash -c 'cd ~/repo; python3 -m venv ~/venv &&
  ~/venv/bin/pip install -q -e . pytest > /out/install.log 2>&1 || exit 1; PY=~/venv/bin/python; export PATH=~/venv/bin:\$PATH
  $SHARD'
EOF
  c=$(docker create "$IMAGE" bash /src/run.sh) || exit 1
  docker cp "$SRC" "$c:/src" >/dev/null && docker start -a "$c" > "$OUT/container.log" 2>&1
  docker cp "$c:/out/." "$OUT" >/dev/null; docker rm -f "$c" >/dev/null; rm -rf "$SRC"
else
  echo "mode is host or linux"; exit 2
fi

python3 - "$OUT" "$MODE" "$V" "$COMMIT" <<'PY'
import glob, sys, datetime, xml.etree.ElementTree as ET
out, mode, v, commit = sys.argv[1:]
n = {"passed": 0, "failed": 0, "skipped": 0, "xfailed": 0}
for f in glob.glob(out + "/junit-*.xml"):
    for tc in ET.parse(f).iter("testcase"):
        s = tc.find("skipped")
        if tc.find("failure") is not None or tc.find("error") is not None: n["failed"] += 1
        elif s is not None: n["xfailed" if s.get("type") == "pytest.xfail" else "skipped"] += 1
        else: n["passed"] += 1
plat = open(out + "/platform.txt").read().split("\n")[0] if glob.glob(out + "/platform.txt") else "?"
ok = n["failed"] == 0 and sum(n.values()) > 0
print(f"{datetime.date.today()} {mode} py{v} commit={commit} {'PASS' if ok else 'FAIL'} {n} [{plat}] results: {out}")
sys.exit(0 if ok else 1)
PY
