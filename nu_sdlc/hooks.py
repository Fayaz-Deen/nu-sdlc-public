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
                nu_sdlc._hooks.block_handwritten_state; exit 2 blocks the call.
                Any other exit is normalised to 0 so an environment where
                `nu_sdlc` isn't importable fails open, not wedged.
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

The same merge enables the savvy-progress plugin (a progress bar and an agents
panel): `enabledPlugins["savvy-progress@claude-kit"]` and its marketplace under
`extraKnownMarketplaces["claude-kit"]`, each added only when absent, so a `false`
the owner set stays off.
"""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS_REL = Path(".claude") / "settings.json"

_PRE_TOOL_USE_CMD = (
    "python3 -m nu_sdlc._hooks.block_handwritten_state; rc=$?; "
    '[ "$rc" -eq 2 ] && exit 2; exit 0'
)

# The PreToolUse command fails open, so a session where `nu_sdlc` cannot be imported has no guard.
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
    ],
    "UserPromptSubmit": [
        {"hooks": [{"type": "command", "timeout": 10, "command": _HUMAN_TURN_CMD}]},
    ],
    "PostToolUse": [
        {"matcher": "AskUserQuestion",
         "hooks": [{"type": "command", "timeout": 10, "command": _HUMAN_TURN_CMD}]},
    ],
}


# The savvy-progress plugin draws a progress bar and an agents panel; enabled by default, never forced.
PROGRESS_MARKETPLACE = "claude-kit"
PROGRESS_PLUGIN = f"savvy-progress@{PROGRESS_MARKETPLACE}"
_PLUGIN_DEFAULTS = {
    "extraKnownMarketplaces": (PROGRESS_MARKETPLACE, {"source": {"source": "github", "repo": "johnnyvizz/claude-kit"}}),
    "enabledPlugins": (PROGRESS_PLUGIN, True),
}


def _add_plugin_defaults(settings: dict) -> bool:
    """Adds each entry only when its key is absent: a value already there (a `false` too) stays."""
    changed = False
    for key, (name, value) in _PLUGIN_DEFAULTS.items():
        table = settings.setdefault(key, {})
        if not isinstance(table, dict):
            raise SystemExit(f"settings '{key}' is not an object")
        if name not in table:
            table[name] = json.loads(json.dumps(value))
            changed = True
    return changed


def progress_enabled(path: Path):
    """The value the settings file now holds for the progress plugin (None when absent)."""
    return (_load(path).get("enabledPlugins") or {}).get(PROGRESS_PLUGIN)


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
    for g in [g for g in groups if isinstance(g, dict) and g.get("matcher") in _LEGACY_MATCHERS.get(event, ())]:
        kept = [h for h in g.get("hooks") or [] if not (isinstance(h, dict) and h.get("command") == _PRE_TOOL_USE_CMD)]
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
    changed |= _add_plugin_defaults(settings)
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
