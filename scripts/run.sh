#!/usr/bin/env bash
# The unattended supervisor: asks `nu-sdlc next` for work and runs one headless Claude Code session
# per hand-out, until `next` says stop. Ported from the NU-AURA engine supervisor (run-engine.sh):
# pid lock, kill switch, fast-death backoff, usage-limit fallback and bounded sleep (roadmap 2.1).
# Supervised mode only until the trust boundary lands (roadmap 6.2): the owner starts it after
# enrolling, and watches it.
#
# Start, in the product repo:  nohup bash <nu-sdlc checkout>/scripts/run.sh > /dev/null 2>&1 &
# Stop:   touch nu-sdlc/.ledger/supervisor/stop   (checked between runs and during every wait)
#         or `nu-sdlc pause`: the next `next` exits 5 and the supervisor stops
# Watch:  tail -f nu-sdlc/.ledger/supervisor/supervisor.log
#
# It stops on `next` exit 3 (awaiting a human: none enrolled, a decision, a sign-off, session-limit),
# 4 (all done), 5 (paused) or any error; on 6 (every story claimed by another worker) it waits and
# asks again. Settings (environment):
#   NU_SDLC_PARALLEL (1)            stories per hand-out: `next --parallel N`
#   NU_SDLC_RUN_ID (supervisor)     the claimant; the same name after a restart gets its claims back
#   NU_SDLC_PERMISSION_MODE (acceptEdits)  bypassPermissions only when the owner sets it
#   NU_SDLC_ALLOWED_TOOLS (Bash,Read,Write,Edit,Glob,Grep,Agent,Skill)  the tools a headless session
#                                   may use without a prompt; nobody answers one, and the guard hook
#                                   still refuses what it refuses (the eval runner's list)
#   NU_SDLC_MAX_RUNS (40)           sessions launched at most; a run that ends at a usage limit is not counted
#   NU_SDLC_PAUSE_BASE (20)         seconds between runs; tripled after each fast death, at most 1800
#   NU_SDLC_FAST_SECS (120)         a run shorter than this did no work; 5 in a row and it gives up
#   NU_SDLC_CLAIMED_WAIT (60)       seconds to wait on exit 6
#   NU_SDLC_FALLBACK_MODEL (claude-opus-5-5)  used until the reset when the default model is refused
#   NU_SDLC_LIMIT_RETRY (1800)      seconds to sleep at a usage limit whose reset cannot be read
#   NU_SDLC_CMD (nu-sdlc on PATH, else `python3 -m nu_sdlc`)   NU_SDLC_PYTHON (python3)
set -u
ROOT="${NU_SDLC_ROOT:-$PWD}"
cd "$ROOT" || exit 1
STATE="${NU_SDLC_STATE:-$ROOT/nu-sdlc}"
[ -d "$STATE" ] || { echo "supervisor: no state folder at $STATE; run \`nu-sdlc init\` first" >&2; exit 1; }
# Under .ledger/: the guard hook refuses agent writes there, so no agent removes the stop file
SUP="$STATE/.ledger/supervisor"
mkdir -p "$SUP"
[ -f "$SUP/.gitignore" ] || printf '*\n' > "$SUP/.gitignore"   # the logs and the stop file never go into a commit
STOP="$SUP/stop"
LOGF="$SUP/supervisor.log"
say() { echo "$(date '+%F %T') supervisor: $*" | tee -a "$LOGF"; }

PY="${NU_SDLC_PYTHON:-python3}"
if [ -n "${NU_SDLC_CMD:-}" ]; then NU="$NU_SDLC_CMD"
elif command -v nu-sdlc >/dev/null 2>&1; then NU=nu-sdlc
else NU="$PY -m nu_sdlc"; fi

if [ -f "$SUP/runner.pid" ] && kill -0 "$(cat "$SUP/runner.pid")" 2>/dev/null; then
  say "another supervisor is running (pid $(cat "$SUP/runner.pid")); not starting a second one"; exit 1
fi
echo $$ > "$SUP/runner.pid"
trap 'rm -f "$SUP/runner.pid"' EXIT

PARALLEL="${NU_SDLC_PARALLEL:-1}"
RUN_ID="${NU_SDLC_RUN_ID:-supervisor}"
MODE="${NU_SDLC_PERMISSION_MODE:-acceptEdits}"
ALLOWED="${NU_SDLC_ALLOWED_TOOLS:-Bash,Read,Write,Edit,Glob,Grep,Agent,Skill}"
MAX_RUNS="${NU_SDLC_MAX_RUNS:-40}"
PAUSE_BASE="${NU_SDLC_PAUSE_BASE:-20}"
FAST_SECS="${NU_SDLC_FAST_SECS:-120}"
CLAIMED_WAIT="${NU_SDLC_CLAIMED_WAIT:-60}"
FALLBACK="${NU_SDLC_FALLBACK_MODEL:-claude-opus-5-5}"
LIMIT_RETRY="${NU_SDLC_LIMIT_RETRY:-1800}"

# A field of the JSON `next` printed: the story ids (`ids`) or the stop reason (`reason`).
field() {
  printf '%s' "$2" | "$PY" -c 'import json, sys
d = json.load(sys.stdin)
print(" ".join(s["story"] for s in d.get("stories", [])) if sys.argv[1] == "ids" else d.get("reason", ""))' "$1" 2>/dev/null
}

# The reset time (epoch seconds, -1 when none can be read) when the run ended at a usage limit, else
# nothing. Only top-level stream-json events count: the session's own text can hold the same words.
LIMIT_PY='import json, re, sys
rl = res = None
for line in open(sys.argv[1], errors="replace"):
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    if isinstance(ev, dict) and ev.get("type") == "rate_limit_event":
        rl = ev.get("rate_limit_info") or {}
    elif isinstance(ev, dict) and ev.get("type") == "result":
        res = ev
def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return -1
if rl is not None and rl.get("status") == "rejected":
    print(num(rl.get("resetsAt")))
elif res is not None and res.get("is_error") is True:
    txt = str(res.get("result") or "")
    if (res.get("api_error_status") == 429 or res.get("api_error_type") == "rate_limit_error"
            or re.search(r"usage limit|hit your (\w+ )?limit|limit reached", txt, re.I)):
        m = re.search(r"\|([0-9]{10})", txt)
        print(int(m.group(1)) if m else -1)'
limit_reset() { "$PY" -c "$LIMIT_PY" "$1" 2>/dev/null; }

# Sleeps in slices of at most 5 s and returns early when the stop file appears.
nap() {
  local end=$(( $(date +%s) + $1 )) left
  while left=$(( end - $(date +%s) )); [ "$left" -gt 0 ]; do
    [ -f "$STOP" ] && return
    sleep $(( left < 5 ? left : 5 ))
  done
}

say "started in $ROOT as claimant $RUN_ID (parallel $PARALLEL, mode $MODE, at most $MAX_RUNS runs)"
i=0; fast=0; pause="$PAUSE_BASE"; fb_until=0
while [ "$i" -lt "$MAX_RUNS" ]; do
  [ -f "$STOP" ] && { say "stop file found, stopping"; break; }
  # shellcheck disable=SC2086
  OUT="$($NU --root "$ROOT" next --parallel "$PARALLEL" --claimant "$RUN_ID" 2>>"$LOGF")"; NEXT=$?
  case "$NEXT" in
    0) ;;
    3) say "awaiting a human: $(field reason "$OUT"); stopping"; break ;;
    4) say "every story is Done or Abandoned; stopping"; break ;;
    5) say "paused by a human (\`nu-sdlc resume\` lifts it); stopping"; break ;;
    6) say "every workable story is claimed by another worker; asking again in ${CLAIMED_WAIT}s"
       nap "$CLAIMED_WAIT"; continue ;;
    *) say "\`nu-sdlc next\` failed with exit $NEXT; stopping"; break ;;
  esac
  IDS="$(field ids "$OUT")"
  [ -n "$IDS" ] || { say "\`nu-sdlc next\` returned work without story ids; stopping"; break; }
  i=$((i + 1))
  RUNLOG="$SUP/run-$(date +%Y%m%d-%H%M%S)-$i.jsonl"
  if [ "$fb_until" -gt "$(date +%s)" ]; then M="$FALLBACK"; else M=default; fb_until=0; fi
  SID="$("$PY" -c 'import uuid; print(uuid.uuid4())')"
  ARGS="$IDS"; [ "$PARALLEL" -gt 1 ] && ARGS="--parallel $PARALLEL $IDS"
  PROMPT="/nu-sdlc run $ARGS
You run headless and unattended: nobody answers a question. The claimant for every \`nu-sdlc next --parallel\` and \`release-claim\` call is $RUN_ID. When \`nu-sdlc next\` says stop, report the JSON it printed and end."
  say "launch $i of $MAX_RUNS for $IDS on $M, session $SID -> $(basename "$RUNLOG")"
  START="$(date +%s)"
  # headless: a tool outside the allowlist is refused, not asked about; the project's own hooks apply
  CLAUDE_ARGS=(-p "$PROMPT" --session-id "$SID" --permission-mode "$MODE" --permission-prompts none
               --allowedTools "$ALLOWED" --setting-sources project --output-format stream-json --verbose)
  [ "$M" = default ] || CLAUDE_ARGS+=(--model "$M")
  claude "${CLAUDE_ARGS[@]}" > "$RUNLOG" 2>&1
  RC=$?; DUR=$(( $(date +%s) - START ))
  say "run $i exited $RC after ${DUR}s"
  # the session's own usage from its result line (usage.py); a session on several stories is recorded on none
  STORY_ARG=""; [ "$PARALLEL" -eq 1 ] && STORY_ARG="--story $IDS"
  # shellcheck disable=SC2086
  $NU --root "$ROOT" usage record-run "$RUNLOG" $STORY_ARG >>"$LOGF" 2>&1 || say "usage of run $i not recorded"
  RESET="$(limit_reset "$RUNLOG")"
  if [ -n "$RESET" ]; then
    now=$(date +%s); R="$RESET"; [ "$RESET" -ge 0 ] || R=unknown
    # refused on the default model: the fallback at once, until the reset plus two minutes
    if [ "$M" = default ] && { [ "$RESET" -lt 0 ] || [ $((RESET + 120)) -gt "$now" ]; }; then
      fb_until=$(( RESET >= 0 ? RESET + 120 : now + LIMIT_RETRY ))
      say "usage limit on default (reset $R): fallback to $FALLBACK at once; run $i not counted"
      i=$((i - 1)); fast=0; pause="$PAUSE_BASE"; continue
    fi
    # refused on the fallback too: sleep until the reset plus two minutes, at most 8 hours
    secs=$(( RESET + 120 - now ))
    { [ "$RESET" -ge 0 ] && [ "$secs" -gt 0 ]; } || secs="$LIMIT_RETRY"
    [ "$secs" -gt 28800 ] && secs=28800
    say "usage limit on $M (reset $R): sleeping ${secs}s until $((now + secs)); run $i not counted"
    i=$((i - 1)); fast=0; pause="$PAUSE_BASE"; fb_until=0
    nap "$secs"; continue
  fi
  if [ "$DUR" -lt "$FAST_SECS" ]; then
    # a run that dies this fast did no work: login expired, overload, a bad flag. Back off.
    fast=$((fast + 1)); pause=$(( pause * 3 > 1800 ? 1800 : pause * 3 ))
    [ "$fast" -ge 5 ] && { say "5 runs in a row died within ${FAST_SECS}s; giving up. Last log: $RUNLOG"; break; }
  else fast=0; pause="$PAUSE_BASE"; fi
  nap "$pause"
done
say "supervisor finished after $i run(s)"
