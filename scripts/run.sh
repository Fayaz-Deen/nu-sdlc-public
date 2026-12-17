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
#   NU_SDLC_SESSION_TIMEOUT (7200)  seconds a session may run; then its whole process group is stopped
#   NU_SDLC_MAX_BUDGET_USD (none)   `--max-budget-usd` for each session
#   NU_SDLC_CMD (nu-sdlc on PATH, else `python3 -m nu_sdlc`)   NU_SDLC_PYTHON (python3)
#   NU_SDLC_NOTIFY (none)           a command you set to be told when the run needs you. It is split like a
#                                   shell would (quotes kept, nothing expanded) and run with two more
#                                   arguments, the event and a one-line message; never through a shell.
#                                   Events: awaiting_human, done, paused, stopped, failed, usage_limit.
#                                   Read from your environment only, never from a file an agent can write.
#   NU_SDLC_NOTIFY_TIMEOUT (10)     seconds the notifier may run; then it is killed. A notifier that
#                                   fails or hangs is logged and never stops or holds up the run.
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
SESSION_TIMEOUT="${NU_SDLC_SESSION_TIMEOUT:-7200}"
# Runs a session in a process group of its own, at most $1 seconds (exit 124 then), output to $2. The group
# is stopped on the timeout and when this launcher is stopped, so no session outlives it unbounded.
LAUNCH='import os, signal, subprocess, sys
limit, log = int(sys.argv[1]), open(sys.argv[2], "w")
p = subprocess.Popen(sys.argv[3:], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
def stop(sig=signal.SIGTERM):
    try:
        os.killpg(p.pid, sig)
    except ProcessLookupError:
        pass
def ended(code):
    stop()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        stop(signal.SIGKILL)
    sys.exit(code)
signal.signal(signal.SIGTERM, lambda *_: ended(143))
signal.signal(signal.SIGINT, lambda *_: ended(130))
try:
    rc = p.wait(timeout=limit)
except subprocess.TimeoutExpired:
    ended(124)
sys.exit(128 - rc if rc < 0 else rc)'
BUDGET="${NU_SDLC_MAX_BUDGET_USD:-}"

# A field of the JSON `next` printed: the story ids (`ids`) or the stop reason (`reason`).
field() {
  printf '%s' "$2" | "$PY" -c 'import json, sys
d = json.load(sys.stdin)
f = sys.argv[1]
print(" ".join(s["story"] for s in d.get("stories", [])) if f == "ids" else (d.get(f) or ""))' "$1" 2>/dev/null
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

# The human's notifier (NU_SDLC_NOTIFY), run with argv [event, message]: no shell sees the message, which
# can hold text an agent wrote (the `next` reason). Bounded by NU_SDLC_NOTIFY_TIMEOUT; its own process
# group is killed then; its output goes to the log. Any failure is a log line, never an exit.
NOTIFY="${NU_SDLC_NOTIFY:-}"
NOTIFY_TIMEOUT="${NU_SDLC_NOTIFY_TIMEOUT:-10}"
NOTIFY_PY='import os, re, shlex, signal, subprocess, sys
cmd, limit, log, event, msg = sys.argv[1:6]
msg = re.sub(r"[\x00-\x1f\x7f]+", " ", msg)[:500]
try:
    argv = shlex.split(cmd) + [event, msg]
    limit = float(limit) if float(limit) > 0 else 10.0
except ValueError as e:
    print(f"notifier not run: {e}"); sys.exit(0)
try:
    with open(log, "a") as out:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
except OSError as e:
    print(f"notifier not run: {e}"); sys.exit(0)
try:
    rc = p.wait(timeout=limit)
except subprocess.TimeoutExpired:
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass
    p.wait()
    print(f"notifier timed out after {limit:g}s and was killed"); sys.exit(0)
if rc:
    print(f"notifier exited {rc}")'
notify() {
  [ -n "$NOTIFY" ] || return 0
  local res
  res="$("$PY" -c "$NOTIFY_PY" "$NOTIFY" "$NOTIFY_TIMEOUT" "$LOGF" "$1" "$2" 2>&1)" || res="notifier not run"
  [ -n "$res" ] && say "$1: $res"
  return 0
}

# E4/C4: what this loop decided, as a decision file in its own folder; `supervisor record` judges it,
# writes the verdict under the reserved name and removes the file. Arguments: key=value pairs.
DECISION_PY='import json, re, sys
d = {}
for kv in sys.argv[2:]:
    k, _, v = kv.partition("=")
    d[k] = int(v) if re.fullmatch(r"-?[0-9]+", v) and k not in ("claimant", "model", "fallback", "log") else v
json.dump(d, open(sys.argv[1], "w"))'
decide() {
  "$PY" -c "$DECISION_PY" "$SUP/decision.json" "$@" 2>>"$LOGF" &&
    $NU --root "$ROOT" supervisor record "$SUP/decision.json" >>"$LOGF" 2>&1 || say "decision not recorded"
}
step() { decide kind=step next="$1" did="$2" ids="${3:-0}" claimant="$RUN_ID"; }
# C4: after a session, the usage-limit or fast-death decision; the CLI reads the reset again from the run log
limit_hit() { decide kind=limit did="$1" model="$M" fallback="$FALLBACK" deaths="$fast" log="$(basename "$RUNLOG")" \
                     at="$2"; }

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
# why the loop ended, for the notifier: the event and its message
EV=stopped; EVMSG="reached NU_SDLC_MAX_RUNS ($MAX_RUNS)"
while [ "$i" -lt "$MAX_RUNS" ]; do
  [ -f "$STOP" ] && { say "stop file found, stopping"; EVMSG="stop file found"; break; }
  # shellcheck disable=SC2086
  OUT="$($NU --root "$ROOT" next --parallel "$PARALLEL" --claimant "$RUN_ID" 2>>"$LOGF")"; NEXT=$?
  case "$NEXT" in
    0) ;;
    3) EV=awaiting_human; EVMSG="awaiting a human: $(field reason "$OUT")"; say "$EVMSG; stopping"; step 3 stop; break ;;
    4) EV=done; EVMSG="every story is Done or Abandoned"; say "$EVMSG; stopping"; step 4 stop; break ;;
    5) EV=paused; EVMSG="paused by a human (\`nu-sdlc resume\` lifts it)"; say "$EVMSG; stopping"; step 5 stop; break ;;
    6) say "every workable story is claimed by another worker; asking again in ${CLAIMED_WAIT}s"
       step 6 wait; nap "$CLAIMED_WAIT"; continue ;;
    *) EV=failed; EVMSG="\`nu-sdlc next\` failed with exit $NEXT"; say "$EVMSG; stopping"; step "$NEXT" stop; break ;;
  esac
  IDS="$(field ids "$OUT")"
  [ -n "$IDS" ] || { EV=failed; EVMSG="\`nu-sdlc next\` returned work without story ids"; say "$EVMSG; stopping"
                     step 0 stop; break; }
  # shellcheck disable=SC2086
  step 0 launch "$(set -- $IDS; echo $#)"
  i=$((i + 1))
  RUNLOG="$SUP/run-$(date +%Y%m%d-%H%M%S)-$i.jsonl"
  # the model `next` names for the stories' class (config models.*), else the default; a usage limit wins
  WANT="$(field model "$OUT")"
  if [ "$fb_until" -gt "$(date +%s)" ]; then M="$FALLBACK"; else M="${WANT:-default}"; fb_until=0; fi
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
  [ -n "$BUDGET" ] && CLAUDE_ARGS+=(--max-budget-usd "$BUDGET")
  "$PY" -c "$LAUNCH" "$SESSION_TIMEOUT" "$RUNLOG" claude "${CLAUDE_ARGS[@]}"
  RC=$?; DUR=$(( $(date +%s) - START ))
  [ "$RC" -eq 124 ] && say "run $i reached the session timeout (${SESSION_TIMEOUT}s); its process group was stopped"
  say "run $i exited $RC after ${DUR}s"
  # the session's own usage from its result line (usage.py); a session on several stories is recorded on none
  STORY_ARG=""; [ "$PARALLEL" -eq 1 ] && STORY_ARG="--story $IDS"
  # shellcheck disable=SC2086
  $NU --root "$ROOT" usage record-run "$RUNLOG" $STORY_ARG >>"$LOGF" 2>&1 || say "usage of run $i not recorded"
  RESET="$(limit_reset "$RUNLOG")"
  if [ -n "$RESET" ]; then
    now=$(date +%s); R="$RESET"; [ "$RESET" -ge 0 ] || R=unknown
    # refused on the chosen model: the fallback at once, until the reset plus two minutes
    if [ "$M" != "$FALLBACK" ] && { [ "$RESET" -lt 0 ] || [ $((RESET + 120)) -gt "$now" ]; }; then
      fb_until=$(( RESET >= 0 ? RESET + 120 : now + LIMIT_RETRY ))
      say "usage limit on $M (reset $R): fallback to $FALLBACK at once; run $i not counted"
      limit_hit fallback "$now"
      i=$((i - 1)); fast=0; pause="$PAUSE_BASE"; continue
    fi
    # refused on the fallback too: sleep until the reset plus two minutes, at most 8 hours
    secs=$(( RESET + 120 - now ))
    { [ "$RESET" -ge 0 ] && [ "$secs" -gt 0 ]; } || secs="$LIMIT_RETRY"
    [ "$secs" -gt 28800 ] && secs=28800
    say "usage limit on $M (reset $R): sleeping ${secs}s until $((now + secs)); run $i not counted"
    limit_hit sleep "$now"
    notify usage_limit "usage limit on $M (reset $R): sleeping ${secs}s, until epoch $((now + secs)); touch $STOP to stop"
    i=$((i - 1)); fast=0; pause="$PAUSE_BASE"; fb_until=0
    nap "$secs"; continue
  fi
  if [ "$DUR" -lt "$FAST_SECS" ]; then
    # a run that dies this fast did no work: login expired, overload, a bad flag. Back off.
    fast=$((fast + 1)); pause=$(( pause * 3 > 1800 ? 1800 : pause * 3 ))
    [ "$fast" -ge 5 ] && { EV=failed; EVMSG="5 runs in a row died within ${FAST_SECS}s; giving up. Last log: $RUNLOG"
                           say "$EVMSG"; limit_hit gave-up "$(date +%s)"; break; }
  else fast=0; pause="$PAUSE_BASE"; fi
  nap "$pause"
done
say "supervisor finished after $i run(s)"
notify "$EV" "$EVMSG; finished after $i run(s) in $ROOT"
