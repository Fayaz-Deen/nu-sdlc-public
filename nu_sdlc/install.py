"""Install the pipeline into a product repo, where Claude Code can find it.

Claude Code discovers project subagents in .claude/agents/*.md and skills in
.claude/skills/<name>/SKILL.md. This repo keeps its sources at agents/ and
skills/enterprise-skills/, so without this step no `/nu-sdlc` command and
no `nu-*` subagent exists in a product repo and the loop never starts.

`nu-sdlc init` runs this; `nu-sdlc install` re-runs it to refresh after the
nu-sdlc checkout changes. Copies, never symlinks (Claude Code and git
both behave more predictably), always overwriting -- the nu-sdlc
checkout is the source of truth, the installed copies are not edited in
place (the PreToolUse hook blocks writes to .claude/agents, .claude/skills
and .claude/settings*.json for that reason).

  agents/nu-*.md                          -> .claude/agents/
  skills/enterprise-skills/nu-sdlc-workflow/ -> .claude/skills/nu-sdlc/
  skills/enterprise-skills/nu-skill-*/    -> .claude/skills/<name>/
  agents/_contracts/stage-registry.json      -> nu-sdlc/stage-registry.json
  architecture-principles/*.md               -> .claude/architecture-principles/
  hooks                                     -> .claude/settings.json (merged)
  savvy-progress plugin (pinned)             -> .claude/settings.json (merged; only with --progress)
  mcp/*.json                                 -> .mcp.json (merged; only with --mcp)

The principles go under .claude/ and not to the repo's own architecture-principles/: the review and
the verify floor refuse a tree with uncommitted files outside nu-sdlc/ and .claude/, and a repo's
own principles win (agents read `architecture-principles/<file>.md` first, the installed copy only
when the repo has none). The installed copy is never a decision basis: `decision decide` cites
`architecture-principles/<file>.md`, checked in the repo or in the nu-sdlc checkout itself.

MCP servers are opt-in: a design tool such as Stitch sends prompts to an outside
service, so `nu-sdlc install` writes .mcp.json only when `--mcp` is given.
The progress plugin is third-party code, so it is opt-in too and pinned to a
reviewed commit; without `--progress` the report only describes an entry already there.

An install with `--assets`, `--mcp`, `--user` or `--progress`, or from a source that is
not this package's own checkout (NU_SDLC_ASSETS counts), copies agent files, the stage
registry or MCP servers from a place an agent could have prepared: it is a human's, and
asks for the passphrase at a terminal (human.authorize). A plain install from the
package's own checkout is not.
"""

from __future__ import annotations

import filecmp
import json
import os
import shutil
from pathlib import Path

from . import hooks
from .artifacts import state_root

WORKFLOW_SRC = Path("skills") / "enterprise-skills" / "nu-sdlc-workflow"
WORKFLOW_DST_NAME = "nu-sdlc"


def _is_checkout(p: Path) -> bool:
    return (p / "agents").is_dir() and (p / WORKFLOW_SRC / "SKILL.md").is_file()


def own_checkout() -> Path | None:
    """The nu-sdlc checkout this package runs from, or None for an installed copy."""
    p = Path(__file__).resolve().parent.parent
    return p if _is_checkout(p) else None


def _authorize(root: Path, src: Path | None, by: str | None, *, user: bool = False, given: bool = False,
               mcp: bool = False, progress: bool = False) -> tuple[str, str] | None:
    """An install that copies from a place an agent could have prepared (`--assets`, or a source
    that is not this package's own checkout: NU_SDLC_ASSETS counts), or that writes MCP servers,
    the progress plugin or ~/.claude, is a human's: (nonce, scope) of the authorization, else None."""
    own = own_checkout()
    outside = src is not None and (own is None or src.resolve() != own)
    if not (user or given or mcp or progress or outside):
        return None
    from . import human
    scope = (f"{'user' if user else 'repo'} assets={src.resolve() if src else '-'}"
             f" mcp={'yes' if mcp else 'no'} progress={'yes' if progress else 'no'}")
    nonce = human.authorize(root, "install", scope, human.default_name(root, by),
                            detail=f"install agents, skills and the stage registry from {human.show(src, 200)} into "
                                   f"{'~/.claude (every repo)' if user else human.show(Path(root).resolve(), 200)}"
                                   + (", with the MCP servers" if mcp else "")
                                   + (", with the progress plugin" if progress else ""))
    return nonce, scope


def _record(root: Path, auth: tuple[str, str] | None) -> None:
    """The install's effect event, citing its authorization."""
    if auth:
        from . import human, memory
        memory.log_event(root, human.STAGE, human.AGENT, "", "info", note=f"install {auth[1]} {human.cite(auth[0])}")


def assets_root() -> Path | None:
    """Where agents/ and skills/ live. In order: $NU_SDLC_ASSETS (set by
    scripts/install-global.sh, so a non-editable install still finds them),
    the checkout this package was imported from (editable install or
    PYTHONPATH), else None."""
    env = os.environ.get("NU_SDLC_ASSETS")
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


def _load_servers(path: Path, what: str) -> dict:
    """A JSON object whose `mcpServers` (if any) is an object. Refuses anything else."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path}: not valid JSON ({e}); fix or remove it before {what}")
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise SystemExit(f"{path}: expected a JSON object with an `mcpServers` object; fix it before {what}")
    return data


def install_mcp(root: Path, assets: Path) -> dict:
    """Merge every mcp/*.json server into root/.mcp.json. Keeps other servers and keys; a server
    of the same name that differs is left as it is and reported in `skipped`."""
    path = Path(root) / ".mcp.json"
    current = _load_servers(path, "running `nu-sdlc install --mcp`") if path.exists() else {}
    servers = dict(current.get("mcpServers", {}))
    added: list[str] = []
    skipped: list[str] = []
    for src in sorted((assets / "mcp").glob("*.json")):
        for name, cfg in _load_servers(src, "installing it").get("mcpServers", {}).items():
            if name not in servers:
                servers[name] = cfg
                added.append(name)
            elif servers[name] != cfg:
                skipped.append(name)
    if added:
        path.write_text(json.dumps({**current, "mcpServers": servers}, indent=2) + "\n", encoding="utf-8")
    return {"path": str(path), "added": added, "skipped": skipped, "changed": bool(added)}


def user_claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))


def install_user(assets: Path | None = None, *, with_hooks: bool = False, root: Path = Path("."),
                 by: str | None = None) -> dict:
    """Agents and skills into ~/.claude/ so `/nu-sdlc` and the `nu-*` subagents are
    visible in every repo on this machine (Claude Code reads ~/.claude/agents and
    ~/.claude/skills as personal ones). Hooks stay per-project by default -- they are
    installed by `nu-sdlc init` into the repo they guard -- unless with_hooks=True.
    A human's: authorized with the passphrase of a human enrolled in `root`."""
    given = assets is not None
    assets = Path(assets) if assets else assets_root()
    if assets is None or not _is_checkout(assets):
        raise SystemExit("no nu-sdlc sources found; pass --assets /path/to/nu-sdlc or set NU_SDLC_ASSETS")
    auth = _authorize(root, assets, by, user=True, given=given)
    _record(root, auth)
    claude = user_claude_dir()
    report: dict = {"target": str(claude), "assets": str(assets), "agents": 0, "skills": 0, "hooks": None}
    for f in sorted((assets / "agents").glob("nu-*.md")):
        report["agents"] += _copy_file(f, claude / "agents" / f.name)
    report["skills"] += _copy_tree(assets / WORKFLOW_SRC, claude / "skills" / WORKFLOW_DST_NAME)
    for d in sorted((assets / "skills" / "enterprise-skills").glob("nu-skill-*")):
        if (d / "SKILL.md").is_file():
            report["skills"] += _copy_tree(d, claude / "skills" / d.name)
    if with_hooks:
        path, changed = hooks.install_settings(claude / "settings.json")
        report["hooks"] = {"path": str(path), "changed": changed}
    return report


def install(root: Path, assets: Path | None = None, *, with_hooks: bool = True, with_mcp: bool = False,
            with_progress: bool = False, by: str | None = None) -> dict:
    """Plain install from this package's own checkout needs no one; any other is a human's (`_authorize`)."""
    root = Path(root)
    settings_path = root / hooks.SETTINGS_REL
    given = assets is not None
    if assets is not None:
        assets = Path(assets)
        if not _is_checkout(assets):
            raise SystemExit(f"{assets}: not a nu-sdlc checkout (expected agents/ and {WORKFLOW_SRC}/SKILL.md)")
    else:
        assets = assets_root()
    auth = _authorize(root, assets, by, given=given, mcp=with_mcp, progress=with_progress)
    # first, so a settings file it refuses is left exactly as it was
    progress = hooks.install_progress(settings_path) if with_progress else None
    report: dict = {"assets": str(assets) if assets else None, "agents": 0, "skills": 0, "principles": 0,
                    "registry": False, "hooks": None}
    if assets is None:
        report["warning"] = ("no nu-sdlc sources found next to the nu-sdlc package; pass --assets "
                             "/path/to/nu-sdlc (agents and the workflow skill were not installed)")
    elif assets.resolve() == root.resolve():
        report["warning"] = "root is the nu-sdlc checkout itself; agents and skills are already in place"
    else:
        claude = root / ".claude"
        for f in sorted((assets / "agents").glob("nu-*.md")):
            report["agents"] += _copy_file(f, claude / "agents" / f.name)
        report["skills"] += _copy_tree(assets / WORKFLOW_SRC, claude / "skills" / WORKFLOW_DST_NAME)
        for d in sorted((assets / "skills" / "enterprise-skills").glob("nu-skill-*")):
            if (d / "SKILL.md").is_file():
                report["skills"] += _copy_tree(d, claude / "skills" / d.name)
        for f in sorted((assets / "architecture-principles").glob("*.md")):
            report["principles"] += _copy_file(f, claude / "architecture-principles" / f.name)
        reg = assets / "agents" / "_contracts" / "stage-registry.json"
        if reg.is_file():
            report["registry"] = _copy_file(reg, state_root(root) / "stage-registry.json")
        if with_mcp:
            report["mcp"] = install_mcp(root, assets)
    if with_hooks:
        path, changed = hooks.install(root)
        report["hooks"] = {"path": str(path), "changed": changed}
    progress = progress or hooks.progress_report(settings_path)
    if progress:
        report["progress"] = progress
    _record(root, auth)
    return report
