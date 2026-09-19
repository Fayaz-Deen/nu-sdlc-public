"""Install the pipeline into a product repo, where Claude Code can find it.

Claude Code discovers project subagents in .claude/agents/*.md and skills in
.claude/skills/<name>/SKILL.md. This repo keeps its sources at agents/ and
skills/enterprise-skills/, so without this step no `/faylo-sdlc` command and
no `faylo-*` subagent exists in a product repo and the loop never starts.

`faylo init` runs this; `faylo install` re-runs it to refresh after the
faylo-sdlc checkout changes. Copies, never symlinks (Claude Code and git
both behave more predictably), always overwriting -- the faylo-sdlc
checkout is the source of truth, the installed copies are not edited in
place (the PreToolUse hook blocks writes to .claude/agents, .claude/skills
and .claude/settings*.json for that reason).

  agents/faylo-*.md                          -> .claude/agents/
  skills/enterprise-skills/faylo-sdlc-workflow/ -> .claude/skills/faylo-sdlc/
  skills/enterprise-skills/faylo-skill-*/    -> .claude/skills/<name>/
  agents/_contracts/stage-registry.json      -> faylo-sdlc/stage-registry.json
  hooks                                      -> .claude/settings.json (merged)
"""

from __future__ import annotations

import filecmp
import os
import shutil
from pathlib import Path

from . import hooks
from .artifacts import state_root

WORKFLOW_SRC = Path("skills") / "enterprise-skills" / "faylo-sdlc-workflow"
WORKFLOW_DST_NAME = "faylo-sdlc"


def _is_checkout(p: Path) -> bool:
    return (p / "agents").is_dir() and (p / WORKFLOW_SRC / "SKILL.md").is_file()


def assets_root() -> Path | None:
    """Where agents/ and skills/ live. In order: $FAYLO_ASSETS (set by
    scripts/install-global.sh, so a non-editable install still finds them),
    the checkout this package was imported from (editable install or
    PYTHONPATH), else None."""
    env = os.environ.get("FAYLO_ASSETS")
    if env and _is_checkout(Path(env).expanduser()):
        return Path(env).expanduser().resolve()
    p = Path(__file__).resolve().parent.parent
    return p if _is_checkout(p) else None


def _copy_file(src: Path, dst: Path) -> bool:
    if dst.exists() and filecmp.cmp(src, dst, shallow=False):
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _copy_tree(src: Path, dst: Path) -> int:
    changed = 0
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        changed += _copy_file(f, dst / f.relative_to(src))
    return changed


def user_claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))


def install_user(assets: Path | None = None, *, with_hooks: bool = False) -> dict:
    """Agents and skills into ~/.claude/ so `/faylo-sdlc` and the `faylo-*` subagents are
    visible in every repo on this machine (Claude Code reads ~/.claude/agents and
    ~/.claude/skills as personal ones). Hooks stay per-project by default -- they are
    installed by `faylo init` into the repo they guard -- unless with_hooks=True."""
    assets = Path(assets) if assets else assets_root()
    if assets is None or not _is_checkout(assets):
        raise SystemExit("no faylo-sdlc sources found; pass --assets /path/to/faylo-sdlc or set FAYLO_ASSETS")
    claude = user_claude_dir()
    report: dict = {"target": str(claude), "assets": str(assets), "agents": 0, "skills": 0, "hooks": None}
    for f in sorted((assets / "agents").glob("faylo-*.md")):
        report["agents"] += _copy_file(f, claude / "agents" / f.name)
    report["skills"] += _copy_tree(assets / WORKFLOW_SRC, claude / "skills" / WORKFLOW_DST_NAME)
    for d in sorted((assets / "skills" / "enterprise-skills").glob("faylo-skill-*")):
        if (d / "SKILL.md").is_file():
            report["skills"] += _copy_tree(d, claude / "skills" / d.name)
    if with_hooks:
        path, changed = hooks.install_settings(claude / "settings.json")
        report["hooks"] = {"path": str(path), "changed": changed}
    return report


def install(root: Path, assets: Path | None = None, *, with_hooks: bool = True) -> dict:
    root = Path(root)
    if assets is not None:
        assets = Path(assets)
        if not _is_checkout(assets):
            raise SystemExit(f"{assets}: not a faylo-sdlc checkout (expected agents/ and {WORKFLOW_SRC}/SKILL.md)")
    else:
        assets = assets_root()
    report: dict = {"assets": str(assets) if assets else None, "agents": 0, "skills": 0, "registry": False, "hooks": None}
    if assets is None:
        report["warning"] = ("no faylo-sdlc sources found next to the faylo package; pass --assets "
                             "/path/to/faylo-sdlc (agents and the workflow skill were not installed)")
    elif assets.resolve() == root.resolve():
        report["warning"] = "root is the faylo-sdlc checkout itself; agents and skills are already in place"
    else:
        claude = root / ".claude"
        for f in sorted((assets / "agents").glob("faylo-*.md")):
            report["agents"] += _copy_file(f, claude / "agents" / f.name)
        report["skills"] += _copy_tree(assets / WORKFLOW_SRC, claude / "skills" / WORKFLOW_DST_NAME)
        for d in sorted((assets / "skills" / "enterprise-skills").glob("faylo-skill-*")):
            if (d / "SKILL.md").is_file():
                report["skills"] += _copy_tree(d, claude / "skills" / d.name)
        reg = assets / "agents" / "_contracts" / "stage-registry.json"
        if reg.is_file():
            report["registry"] = _copy_file(reg, state_root(root) / "stage-registry.json")
    if with_hooks:
        path, changed = hooks.install(root)
        report["hooks"] = {"path": str(path), "changed": changed}
    return report
