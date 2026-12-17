#!/usr/bin/env bash
# The convergence check from the validation loop (agents/_docs/orchestrator-audit-and-requirements.md).
# Runs everything that has ever caught a real defect, in one command. Exit 0 = no findings.
set -u; cd "$(dirname "$0")/.."; F=0
bad(){ echo "  FINDING: $1"; F=$((F+1)); }
echo "== tests, both environments =="
# -rfE: a failure prints its test id, so a run on CI names the test that failed
# the exit status too: a missing pytest or a run that collects nothing prints no "failed"
# VALIDATE_TESTS=sharded: CI runs the tests in parallel shards (scripts/test-shard.py, both environments)
# and the job that needs them all fails unless every shard passed; this run does the other checks
[ "${VALIDATE_TESTS:-}" = sharded ] && echo "  run by the CI shards (scripts/test-shard.py)"
[ "${VALIDATE_TESTS:-}" = sharded ] || for e in "env -u CLAUDECODE" "env CLAUDECODE=1"; do o=$($e python3 -m pytest nu_sdlc/tests -q -rfE -p no:cacheprovider 2>&1); rc=$?; r=$(echo "$o" | tail -1); echo "  $e: $r"; echo "$o" | grep -E "^(FAILED|ERROR) " | sed 's/^/    /'; { [ $rc -ne 0 ] || echo "$r" | grep -qE "(^| )[0-9]+ (failed|errors?)([ ,]|$)"; } && bad "tests ($e, exit $rc)"; done
echo "== scan + gate =="; python3 -m nu_sdlc scan | tail -1 | sed 's/^/  /'; python3 -m nu_sdlc gate | tail -1 | sed 's/^/  /'
python3 -m nu_sdlc scan >/dev/null && python3 -m nu_sdlc gate >/dev/null || bad "scan/gate"
echo "== prompts and agents only name CLI verbs that exist; human-only verbs block, others allow =="
python3 - <<'PYEOF' || bad "prompt/CLI/hook consistency"
import re, pathlib, sys; sys.path.insert(0, ".")
from nu_sdlc import cli; from nu_sdlc._hooks import block_handwritten_state as h
verbs = set(cli.build()._subparsers._group_actions[0].choices); problems = []
files = list(pathlib.Path("skills/enterprise-skills/nu-sdlc-workflow").rglob("*.md")) + list(pathlib.Path("agents").glob("nu-*.md")) + [pathlib.Path("README.md"), pathlib.Path("docs/REFERENCE.md")]
for p in files:
    for m in re.finditer(r"`((?:python3 -m nu_sdlc|nu-sdlc) ([a-z-]+)[^`]*)`", p.read_text()):
        if m.group(2) not in verbs: problems.append(f"{p.name}: unknown verb {m.group(2)}")
        c = m.group(1); c = c if c.startswith("python3") else "python3 -m " + c
        rc, _ = h.decide({"tool_name": "Bash", "tool_input": {"command": c}})
        if (rc == 2) != bool(re.search(r"nu[-_]sdlc (decision resolve|verify mark|signoff|pause|resume|profile (set|accept)|pr open|human (enroll|audit)|release (record|rollback)|review restamp)\b|nu[-_]sdlc install\b.*--(assets|mcp|user|progress)\b", c)): problems.append(f"{p.name}: hook mismatch on {c[:50]}")
print("  " + ("; ".join(problems) if problems else "consistent")); sys.exit(1 if problems else 0)
PYEOF
echo "== stale text (excluding the Status section's history) =="
g=$(grep -rnE "audit (trail|log)|ships silently|editing (that|the) line directly|WORKFLOW-STAGE-MAPPING|[0-9]+ tests" README.md docs/REFERENCE.md CLAUDE.md AGENTS.md agents/nu-*.md agents/_contracts skills/enterprise-skills 2>/dev/null | grep -v "nothing ships silently")
[ -z "$g" ] && echo "  none" || { echo "$g" | head; bad "stale text"; }
echo "== registry consistent with agents and stage prompts =="
python3 - <<'PYEOF' || bad "registry"
import json, re, pathlib, sys
reg = json.load(open("agents/_contracts/stage-registry.json")); agents = {p.stem for p in pathlib.Path("agents").glob("nu-*.md")}; ok = True
for s in reg["stages"]:
    ok &= all(a in agents for a in re.findall(r"nu-[a-z-]+", s["agent"])) and pathlib.Path(f"skills/enterprise-skills/nu-sdlc-workflow/stages/{s['stage']}.md").exists()
for t in reg["triggers"].values(): ok &= all(t[k] in agents for k in ("on_fail", "on_new_work_item") if k in t)
print("  consistent" if ok else "  INCONSISTENT"); sys.exit(0 if ok else 1)
PYEOF
echo "== fresh install + end-to-end with a hard-gate story =="
# the installed command when there is one: `python3` on PATH may be an interpreter nu-sdlc was never installed into
FA="python3 -m nu_sdlc"; command -v nu-sdlc >/dev/null && FA="nu-sdlc"
# the human of this throwaway repo: a store of its own and a random passphrase that only `hu` types
T=$(mktemp -d); export NU_SDLC_HUMAN_STORE="$T.human/humans.json"; PW=$(python3 -c "import secrets;print(secrets.token_hex(16))")
H="$PWD/evals/as_human.py"; hu(){ ( cd "$T" && NU_SDLC_EVAL_PASSPHRASE=$PW python3 "$H" -- $FA "$@" ); }
# no terminal at all (a new session, stdin closed): what an agent's Bash tool has, even with CLAUDECODE cleared
nt(){ ( cd "$T" && env -u CLAUDECODE python3 -c 'import subprocess,sys; sys.exit(subprocess.run(sys.argv[1:], start_new_session=True, stdin=subprocess.DEVNULL).returncode)' $FA "$@" ); }
( cd "$T" && git init -q -b main . && git -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false commit -q --allow-empty -m init && env -u PYTHONPATH $FA init --product t >/dev/null </dev/null ) || bad "init ($FA)"
( cd "$T" && NU_SDLC_EVAL_PASSPHRASE=$PW python3 "$H" --enroll human >/dev/null ) || bad "enroll the human"
id(){ python3 -c "import json,sys;print(json.load(sys.stdin)['id'])"; }; fa(){ ( cd "$T" && env -u CLAUDECODE $FA "$@" </dev/null ); }
# the reviewer runs as an Agent tool call: the PreToolUse payload Claude Code sends, fed to the run hook (reviewer_runs)
run_of(){ printf '{"hook_event_name":"PreToolUse","tool_name":"Agent","tool_use_id":"toolu_v","tool_input":{"subagent_type":"%s","prompt":"review %s"}}' "$1" "$2" | CLAUDE_PROJECT_DIR="$T" python3 -m nu_sdlc._hooks.agent_run; }
EP=$(fa new epic E | id); A=$(fa new story A --epic "$EP" --tier hard-gate --ac a --verify "shell true" --field Blast-Radius=a.txt | id)
# AGENTS.md rule 3: init turns the check on, and the record is a security review file (security_review_kind)
export NU_SDLC_WORKSPACE_ROOT="$T.ws"; mkdir -p "$T.ws"; printf 'No findings.\n\nChecked: the story\n' > "$T.ws/threat-model.md"
fa review request "$A" --kind security --by nu-architect >/dev/null && run_of nu-security-architect "$A" && fa new review t --kind security --story "$A" \
  --reviewer nu-security-architect --findings-file "$T.ws/threat-model.md" >/dev/null || bad "security review"
# in git, In Progress needs a recorded `branch start`; Done needs a change of its own on the branch, merged
fa transition "$A" Ready >/dev/null; fa branch start "$A" >/dev/null
( cd "$T" && echo a > a.txt && git add a.txt && git -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false commit -q -m a )
fa transition "$A" "In Progress" >/dev/null; fa verify run "$A" >/dev/null
# the code review: Stage 10 work on record gives the author's seat, a request, then findings that name a changed file
fa log 10-implementation nu-backend-engineer "$A" ok >/dev/null; fa review request "$A" --kind code --by nu-qa-reviewer >/dev/null
run_of nu-code-reviewer "$A"; fa new review r --story "$A" --reviewer nu-code-reviewer --body "$(printf 'No findings.\n\nChecked: a.txt\n')" >/dev/null || bad "code review"
fa transition "$A" Verified >/dev/null
fa next >/dev/null; [ $? -eq 3 ] || bad "hard-gate story handed to an agent"
( cd "$T" && CLAUDECODE=1 $FA signoff "$A" --by human >/dev/null 2>&1 ) && bad "agent signed off"
( cd "$T" && CLAUDECODE=1 $FA profile set commands.test null >/dev/null 2>&1 ) && bad "agent changed the profile"
nt signoff "$A" >/dev/null 2>&1 && bad "signed off with no terminal"
nt profile set commands.test null >/dev/null 2>&1 && bad "changed the profile with no terminal"
( cd "$T" && NU_SDLC_EVAL_PASSPHRASE=not-the-passphrase python3 "$H" -- $FA signoff "$A" >/dev/null 2>&1 ) && bad "signed off with a wrong passphrase"
hu signoff "$A" --by human >/dev/null || bad "human signoff"; fa gate --release --story "$A" >/dev/null 2>&1 && bad "released without a floor pass"
fa verify floor "$A" >/dev/null 2>&1 && bad "floor passed with no start commit and no test command"
fa branch start "$A" >/dev/null || bad "branch start"; hu profile set commands.test null >/dev/null || bad "human profile set"
for c in sast deps; do hu profile set commands.$c null >/dev/null || bad "human profile set $c"; done
fa verify floor "$A" >/dev/null && fa gate --release --story "$A" >/dev/null \
  && ( cd "$T" && B=$(git branch --show-current) && git switch -q main \
       && git -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false merge -q --no-ff -m "merge A" "$B" ) \
  && fa transition "$A" Done >/dev/null || bad "human release path"
fa next >/dev/null; [ $? -eq 4 ] || bad "not all-done after release"
# a story with no `branch start`: the floor refuses for the missing start commit alone (the test command is off)
B=$(fa new story B --epic "$EP" --tier async-review --ac b --verify "shell true" | id)
out=$(fa verify floor "$B" 2>&1) && bad "floor passed with no start commit"
echo "$out" | grep -q "no start commit" || bad "the floor's refusal does not name the missing start commit"
fa gate >/dev/null || bad "product gate"
hu human audit >/dev/null || bad "human audit"; rm -rf "$T" "$T.human" "$T.ws"; echo "  ok"
echo "== RESULT: $F finding(s) =="; exit $F
