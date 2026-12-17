"""Claude Code hooks that travel with the pipeline.

The hooks are defined once here and installed into a product repo's
.claude/settings.json by `nu-sdlc init` (and `nu-sdlc hooks install`), so every
repo the pipeline runs in gets them without anyone copying files around.
This conventions repo's own .claude/settings.json is generated the same
way, so the two can't drift.

  The first three pass --root "$CLAUDE_PROJECT_DIR" because Claude Code runs hook
  commands in the current working directory, which an agent may have `cd`ed
  out of; PreToolUse itself is path-regex based and cwd-independent.
  SessionEnd hooks share a 1.5 s budget by default; explicit timeouts raise it.

  SessionStart  logs a `session` start event and prints `nu-sdlc status`,
                which Claude Code injects as context -- every session opens
                knowing the current delivery state. It also prints one line
                when the guard cannot be imported: the guard is then off.
  SessionEnd    logs the matching `ok` event, so `nu-sdlc history --summary`
                reports session durations alongside stage cycle times.
  PreToolUse    (Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*) runs
                nu_sdlc._hooks.block_handwritten_state; exit 2 blocks the call,
                exit 0 allows it only with the one-time token the wrapper passed
                printed back. Anything else (nu_sdlc not importable, a crash, a
                python3 that exits 0 without deciding) runs a shell fallback: a
                protected action (push, merge, commit, sign-off, state or
                agent-config write, non-read MCP tool) is blocked, anything else
                allowed. Fails closed, not wedged.
  PreToolUse    (Agent|Task) runs nu_sdlc._hooks.agent_run: one `agent-run` event per
                story or epic id the prompt names, so `nu-sdlc new review` can tell the
                reviewer agent was started. Never blocks.
  UserPromptSubmit, and PostToolUse on AskUserQuestion, run
                nu_sdlc._hooks.human_turn: one reply of the human is counted, so
                `nu-sdlc interview confirm` can tell that the human spoke after the
                last answer was recorded.

Commands are portable (`python3 -m nu_sdlc`), so the settings file can be
committed. They rely on `nu_sdlc` being importable from the product repo:
`pip install -e /path/to/nu-sdlc` (agents/_docs/decision-0001-packaging.md),
or `PYTHONPATH` for a bare checkout.

Install is idempotent and merges: an existing settings file keeps every
hook it already had; ours are added only if a hook with the identical
command is not already present under the same event and matcher.

The merge writes nothing about the savvy-progress plugin (a third-party progress
bar and agents panel). `install_progress`, run only by `nu-sdlc install --progress`,
adds its marketplace pinned to a reviewed commit with auto-update off, and enables
it only when the key is absent, so a `false` the owner set stays off. Plugin
entries already in a settings file are never removed.
"""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS_REL = Path(".claude") / "settings.json"

from ._hooks.fallback import PROTECTED as _FALLBACK_PATTERN

# The guard decides (exit 0 or 2). Any other exit means Python could not run it (nu_sdlc not
# importable, a crash before main): then the same coarse pattern the guard's own fallback uses blocks
# a protected action from the saved payload, and anything else goes on. Fail closed, not wedged.
# The guard runs from the project root, never from the folder the session's shell is in: Python puts
# the working folder first on its path, so in a folder that holds a `nu_sdlc/` of its own the guard
# that ran would be that one. At the project root the guard refuses such a file (its shadow rule).
_OLD_FALLBACK_TAIL = (
    '[ "$rc" -eq 0 ] && exit 0; [ "$rc" -eq 2 ] && exit 2; '
    f"printf '%s' \"$p\" | grep -Eq '{_FALLBACK_PATTERN}|\"tool_name\": *\"mcp__' && "
    '{ echo "nu-sdlc guard did not run (exit $rc): a protected action is blocked until python3 -m nu_sdlc '
    'works; ordinary edits and reads still run" >&2; exit 2; }; exit 0'
)
# An allow counts only with this call's one-time token on the guard's stdout: a python3 that exits 0
# without deciding (a shim, a planted .pth that ends the process) falls to the fallback like a crash.
# shortcut: code running inside the guard's own interpreter can still read the token; the fix for that
# is state owned by another OS user (readiness report P0-1).
_FALLBACK_TAIL = (
    'case "$o" in *"nu-sdlc-guard-allow $n"*) [ "$rc" -eq 0 ] && [ -n "$n" ] && exit 0;; esac; '
    '[ "$rc" -eq 2 ] && exit 2; '
    f"printf '%s' \"$p\" | grep -Eq '{_FALLBACK_PATTERN}|\"tool_name\": *\"mcp__' && "
    '{ echo "nu-sdlc guard did not run or did not decide (exit $rc): a protected action is blocked until '
    'python3 -m nu_sdlc works; ordinary edits and reads still run" >&2; exit 2; }; exit 0'
)
_PRE_TOOL_USE_CMD = (
    "p=$(cat); n=$(od -An -N8 -tx1 /dev/urandom 2>/dev/null | tr -d ' \\n'); "
    'o=$(printf \'%s\' "$p" | (cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null; '
    'NU_SDLC_GUARD_NONCE="$n" python3 -m nu_sdlc._hooks.block_handwritten_state)); rc=$?; ' + _FALLBACK_TAIL
)
# the commands of earlier versions: `merge` replaces each with the one above
_OLD_PRE_TOOL_USE_CMDS = (
    "python3 -m nu_sdlc._hooks.block_handwritten_state; rc=$?; "
    '[ "$rc" -eq 2 ] && exit 2; exit 0',
    # the guard run from the shell's own folder (before the project-root rule above)
    'p=$(cat); printf \'%s\' "$p" | python3 -m nu_sdlc._hooks.block_handwritten_state; rc=$?; ' + _OLD_FALLBACK_TAIL,
    # exit 0 allowed without a token (before the allow token)
    'p=$(cat); printf \'%s\' "$p" | (cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null; '
    'python3 -m nu_sdlc._hooks.block_handwritten_state); rc=$?; ' + _OLD_FALLBACK_TAIL,
)

# When `nu_sdlc` cannot be imported the guard runs only its shell fallback (protected actions blocked).
# SessionStart says so in one line, which Claude Code shows the session.
_GUARD_CHECK_CMD = (
    'python3 -c "import nu_sdlc._hooks.block_handwritten_state" >/dev/null 2>&1 || '
    "echo 'nu-sdlc: the PreToolUse guard is NOT active in this session: python3 cannot import "
    "nu_sdlc. Fix: pip install -e <nu-sdlc checkout>, or set PYTHONPATH to the checkout, then start a new session.'"
)

_GUARD_MATCHER = "Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*"
# matchers the guard group had in earlier versions: `merge` takes the guard out of such a group
_LEGACY_MATCHERS = {"PreToolUse": ("Bash|Edit|Write|MultiEdit",)}

# counts a reply of the human for `nu-sdlc interview confirm`; reads CLAUDE_PROJECT_DIR itself, prints nothing
_HUMAN_TURN_CMD = "python3 -m nu_sdlc._hooks.human_turn >/dev/null 2>&1 || true"

# records an Agent tool call's run for the review check; reads CLAUDE_PROJECT_DIR itself, prints nothing
_AGENT_RUN_CMD = "python3 -m nu_sdlc._hooks.agent_run >/dev/null 2>&1 || true"

_ROOT = '--root "${CLAUDE_PROJECT_DIR:-.}"'   # hooks run in the *current* cwd, which an agent may have changed

HOOKS: dict[str, list[dict]] = {
    "SessionStart": [
        {"hooks": [{"type": "command", "timeout": 20, "command":
            f'python3 -m nu_sdlc {_ROOT} log session claude-code "" started >/dev/null 2>&1; '
            f"python3 -m nu_sdlc {_ROOT} status 2>/dev/null || true"},
                   {"type": "command", "timeout": 10, "command": _GUARD_CHECK_CMD}]},
    ],
    "SessionEnd": [
        {"hooks": [{"type": "command", "timeout": 10, "command":
            f'python3 -m nu_sdlc {_ROOT} log session claude-code "" ok >/dev/null 2>&1 || true'}]},
    ],
    "PreToolUse": [
        {"matcher": _GUARD_MATCHER,
         "hooks": [{"type": "command", "timeout": 20, "command": _PRE_TOOL_USE_CMD}]},
        {"matcher": "Agent|Task",
         "hooks": [{"type": "command", "timeout": 10, "command": _AGENT_RUN_CMD}]},
    ],
    "UserPromptSubmit": [
        {"hooks": [{"type": "command", "timeout": 10, "command": _HUMAN_TURN_CMD}]},
    ],
    "PostToolUse": [
        {"matcher": "AskUserQuestion",
         "hooks": [{"type": "command", "timeout": 10, "command": _HUMAN_TURN_CMD}]},
    ],
}


# The savvy-progress plugin draws a progress bar and an agents panel; third-party, so opt-in (`install --progress`).
PROGRESS_MARKETPLACE = "claude-kit"
PROGRESS_PLUGIN = f"savvy-progress@{PROGRESS_MARKETPLACE}"
PROGRESS_REPO = "johnnyvizz/claude-kit"
PROGRESS_REF = "c871c153ead54ad9547cc717d0f3e5a676c73986"  # the full commit whose hooks/register.tsx was reviewed
_PINNED_MARKETPLACE = {"source": {"source": "github", "repo": PROGRESS_REPO, "ref": PROGRESS_REF}, "autoUpdate": False}
_OLD_UNPINNED_MARKETPLACE = {"source": {"source": "github", "repo": PROGRESS_REPO}}   # what earlier versions wrote
PROGRESS_INSTALL_CMD = f"claude plugin install {PROGRESS_PLUGIN} --scope project"
# savvy-flow: tiered implementation workers (light, medium, careful, heavy, fable), markdown only, from
# the same marketplace at the same pinned commit; opt-in (`install --flow`). Never a reviewer or approver.
FLOW_PLUGIN = f"savvy-flow@{PROGRESS_MARKETPLACE}"
FLOW_INSTALL_CMD = f"claude plugin install {FLOW_PLUGIN} --scope project"
# The one place the worker agents are named. Only FLOW_COORDINATOR (the Stage 10 author seat) lists them in
# its Agent(...) tool; scan flags them on any other agent, and the run hook records their runs (audit only).
FLOW_COORDINATOR = "nu-developer"
FLOW_WORKERS = ("savvy-flow:savvy-light", "savvy-flow:savvy-medium", "savvy-flow:savvy-careful",
                "savvy-flow:savvy-heavy", "savvy-flow:savvy-fable")


def _table(settings: dict, key: str) -> dict:
    table = settings.get(key, {})
    if not isinstance(table, dict):
        raise SystemExit(f"settings '{key}' is not an object")
    return table


def _lenient(settings: dict, key: str) -> dict:
    """For reporting only: a value that is not an object reads as empty, so a plain install never fails on it."""
    table = settings.get(key)
    return table if isinstance(table, dict) else {}


def _plugin_state(settings: dict, plugin: str, install_cmd: str, note: str | None) -> dict:
    market = _lenient(settings, "extraKnownMarketplaces").get(PROGRESS_MARKETPLACE)
    source = market.get("source") if isinstance(market, dict) else None
    ref = source.get("ref") if isinstance(source, dict) else None
    pinned = ref == PROGRESS_REF and isinstance(market, dict) and market.get("autoUpdate") is False
    return {"plugin": plugin, "enabled": _lenient(settings, "enabledPlugins").get(plugin),
            "ref": ref, "pinned": pinned, "install": install_cmd, "note": note}


def _progress_state(settings: dict, note: str | None) -> dict:
    return _plugin_state(settings, PROGRESS_PLUGIN, PROGRESS_INSTALL_CMD, note)


def _plugin_report(path: Path, plugin: str, install_cmd: str, flag: str) -> dict | None:
    """None unless the settings file names this plugin. A marketplace entry with no plugin key of its own
    counts for savvy-progress only (what earlier versions wrote), and only when savvy-flow is not named:
    the shared marketplace must not make one plugin's report appear for the other."""
    settings = _load(path)
    plugins = _lenient(settings, "enabledPlugins")
    if plugin not in plugins:
        orphan_market = (PROGRESS_MARKETPLACE in _lenient(settings, "extraKnownMarketplaces")
                         and FLOW_PLUGIN not in plugins)
        if plugin != PROGRESS_PLUGIN or not orphan_market:
            return None
    report = _plugin_state(settings, plugin, install_cmd, None)
    if report["enabled"] is True and not report["pinned"]:
        report["note"] = ("the plugin is enabled but not pinned to the reviewed commit; "
                          f"run `nu-sdlc install {flag}` to pin it, or remove both entries")
    return report


def progress_report(path: Path) -> dict | None:
    """What the settings file holds for the plugin, without changing it; None when it holds nothing."""
    return _plugin_report(path, PROGRESS_PLUGIN, PROGRESS_INSTALL_CMD, "--progress")


def flow_report(path: Path) -> dict | None:
    """The same for savvy-flow; None unless the settings file names the plugin."""
    if FLOW_PLUGIN not in _lenient(_load(path), "enabledPlugins"):
        return None
    return _plugin_report(path, FLOW_PLUGIN, FLOW_INSTALL_CMD, "--flow")


def _install_plugin(path: Path, plugin: str, install_cmd: str) -> dict:
    """Pins the marketplace and enables the plugin when absent; an owner's `false` and a `claude-kit`
    entry of another source stay as they are, and the report's note says so."""
    settings = _load(path)
    markets, plugins = _table(settings, "extraKnownMarketplaces"), _table(settings, "enabledPlugins")
    changed, kept = False, []
    current = markets.get(PROGRESS_MARKETPLACE)
    if current is None or current == _OLD_UNPINNED_MARKETPLACE:
        settings["extraKnownMarketplaces"] = {**markets, PROGRESS_MARKETPLACE: json.loads(json.dumps(_PINNED_MARKETPLACE))}
        changed = True
    elif current != _PINNED_MARKETPLACE:
        kept.append(f"the `{PROGRESS_MARKETPLACE}` marketplace entry with another source")
    if plugin not in plugins:
        settings["enabledPlugins"] = {**plugins, plugin: True}
        changed = True
    elif plugins[plugin] is not True:
        kept.append(f"`{plugin}` set to {json.dumps(plugins[plugin])}")
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    note = f"left untouched: {' and '.join(kept)}." if kept else None
    return {**_plugin_state(settings, plugin, install_cmd, note), "changed": changed}


def install_progress(path: Path) -> dict:
    return _install_plugin(path, PROGRESS_PLUGIN, PROGRESS_INSTALL_CMD)


def install_flow(path: Path) -> dict:
    """savvy-flow from the same pinned marketplace commit; same rules as install_progress."""
    return _install_plugin(path, FLOW_PLUGIN, FLOW_INSTALL_CMD)


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path}: not valid JSON ({e}); fix or remove it before installing hooks")
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected a JSON object at top level")
    return data


def _upgrade_legacy(event: str, groups: list) -> bool:
    """Takes our guard command out of a group under a matcher of an earlier version, and drops the
    group only when nothing is left in it; the merge then adds the guard under the current matcher.
    A user's own hook in that group keeps its matcher: it must not start to run for MCP tools."""
    changed = False
    ours = {_PRE_TOOL_USE_CMD, *_OLD_PRE_TOOL_USE_CMDS}
    for g in [g for g in groups if isinstance(g, dict) and (g.get("matcher") in _LEGACY_MATCHERS.get(event, ())
                                                           or event == "PreToolUse")]:
        drop = ours if g.get("matcher") in _LEGACY_MATCHERS.get(event, ()) else set(_OLD_PRE_TOOL_USE_CMDS)
        kept = [h for h in g.get("hooks") or [] if not (isinstance(h, dict) and h.get("command") in drop)]
        if kept == (g.get("hooks") or []):
            continue
        changed = True
        if kept:
            g["hooks"] = kept
        else:
            groups.remove(g)
    return changed


def merge(settings: dict) -> tuple[dict, bool]:
    """Returns (merged settings, changed)."""
    changed = False
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise SystemExit("settings 'hooks' is not an object")
    for event, groups in HOOKS.items():
        existing_groups = hooks.setdefault(event, [])
        if not isinstance(existing_groups, list):
            raise SystemExit(f"settings hooks.{event} is not a list")
        changed |= _upgrade_legacy(event, existing_groups)
        for group in groups:
            matcher = group.get("matcher")
            target = next(
                (g for g in existing_groups if isinstance(g, dict) and g.get("matcher") == matcher), None
            )
            if target is None:
                existing_groups.append(json.loads(json.dumps(group)))
                changed = True
                continue
            target_hooks = target.setdefault("hooks", [])
            present = {h.get("command") for h in target_hooks if isinstance(h, dict)}
            for h in group["hooks"]:
                if h["command"] not in present:
                    target_hooks.append(dict(h))
                    changed = True
    return settings, changed


def install_settings(path: Path) -> tuple[Path, bool]:
    settings, changed = merge(_load(path))
    if changed or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return path, changed


def install(root: Path) -> tuple[Path, bool]:
    path = Path(root) / SETTINGS_REL
    settings, changed = merge(_load(path))
    if changed or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return path, changed
