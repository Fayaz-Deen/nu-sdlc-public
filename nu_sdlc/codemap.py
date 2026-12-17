"""The codebase index (roadmap 5.3): which repo file imports which, each file's dependents, and the
tests that cover it, in nu-sdlc/codemap.json (CLI-owned).

`nu-sdlc adopt` builds it; every read rebuilds it when HEAD has moved since, so it follows each
merge without a step of its own. `nu-sdlc codemap impact <path>...` reads it for a Blast-Radius
suggestion: the paths, the files that import them and the tests of both.

Imports are read with patterns, not a parser: Python (`import a.b`, `from .x import y`) and
JavaScript/TypeScript relative specifiers (`import ... from './x'`, `require('../y')`, `import('./z')`).
Only imports that resolve to a file in the repo count; packages and the standard library do not.
shortcut: no other language and no dynamic import is seen; a suggestion is a start for the architect,
never the whole blast radius. Upgrade with a language's own parser when a product needs it.
"""

from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path
from typing import Any

from . import artifacts, gitio
from .adopt import _tracked_files
from .floor import is_test_file

FILE = "codemap.json"
_MAX_BYTES = 512_000
_PY = re.compile(r"^[ \t]*(?:from[ \t]+(\.*[\w.]*)[ \t]+import[ \t]+\(?([\w*, \t]+)|import[ \t]+([\w., \t]+))", re.M)
_JS = re.compile(r"""(?:\bfrom\s*|\brequire\s*\(\s*|\bimport\s*\(\s*|\bimport\s+)(['"])(\.{1,2}/[^'"]+)\1""")
_JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
_JS_TRY = ("", *_JS_EXT, *(f"/index{e}" for e in _JS_EXT))


def path(root: Path) -> Path:
    return artifacts.state_root(root) / FILE


def _py_targets(src: str, text: str, files: set[str]) -> set[str]:
    here = posixpath.dirname(src)
    out: set[str] = set()

    def module(dotted: str, base: str) -> None:
        stem = posixpath.join(base, *dotted.split(".")) if dotted else base
        for cand in (f"{stem}.py", f"{stem}/__init__.py", f"src/{stem}.py", f"src/{stem}/__init__.py"):
            cand = posixpath.normpath(cand)
            if cand in files:
                out.add(cand)
                return

    for m in _PY.finditer(text):
        if m[3]:                                          # import a.b, c
            for name in m[3].split(","):
                if name.split():
                    module(name.split()[0], "")
            continue
        dots = len(m[1]) - len(m[1].lstrip("."))
        base = here
        for _ in range(max(dots - 1, 0)):
            base = posixpath.dirname(base)
        mod = m[1].lstrip(".")
        start = base if dots else ""
        module(mod, start)
        for name in m[2].replace("(", "").split(","):     # `from pkg import sub` may name a module
            name = name.strip().split(" ")[0]
            if name and name != "*":
                module(f"{mod}.{name}" if mod else name, start)
    out.discard(src)
    return out


def _js_targets(src: str, text: str, files: set[str]) -> set[str]:
    out = set()
    for m in _JS.finditer(text):
        stem = posixpath.normpath(posixpath.join(posixpath.dirname(src), m[2]))
        hit = next((stem + t for t in _JS_TRY if stem + t in files), None)
        if hit and hit != src:
            out.add(hit)
    return out


def build(root: Path) -> dict[str, Any]:
    root = Path(root)
    tracked = [p for p in _tracked_files(root) if p.is_file()]
    files = {p.relative_to(root).as_posix() for p in tracked}
    imports: dict[str, list[str]] = {}
    for p in tracked:
        rel = p.relative_to(root).as_posix()
        if rel.startswith("nu-sdlc/") or p.suffix not in (".py", *_JS_EXT) or p.stat().st_size > _MAX_BYTES:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found = _py_targets(rel, text, files) if p.suffix == ".py" else _js_targets(rel, text, files)
        if found:
            imports[rel] = sorted(found)
    dependents: dict[str, list[str]] = {}
    for src, targets in imports.items():
        for t in targets:
            dependents.setdefault(t, []).append(src)
    tests: dict[str, list[str]] = {}
    for t, users in dependents.items():
        if (covered := sorted(u for u in users if is_test_file(u))):
            tests[t] = covered
    return {"head": gitio.head(root), "files": len(files), "imports": imports,
            "dependents": {k: sorted(v) for k, v in sorted(dependents.items())}, "tests": tests}


def write(root: Path) -> dict[str, Any]:
    data = build(root)
    path(root).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return data


def load(root: Path) -> dict[str, Any]:
    """The index for the current HEAD: the stored one, else built again and stored."""
    try:
        data = json.loads(path(root).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("head") == gitio.head(root) and data.get("head"):
            return data
    except (OSError, ValueError):
        pass
    return write(root)


MALFORMED = ("config architecture_rules is not a list of rules, each {name, from, not_to}, {name, no_cycle} or "
             "{name, new_dependency: \"review\"}; a human fixes it")


def _rule_kind(r: Any) -> str | None:
    """Which kind of architecture rule `r` is, or None when it is malformed."""
    if not isinstance(r, dict) or not (isinstance(r.get("name"), str) and r["name"]):
        return None
    if all(isinstance(r.get(k), str) and r[k] for k in ("from", "not_to")):
        return "forbidden"
    if isinstance(r.get("no_cycle"), str) and r["no_cycle"]:
        return "cycle"
    if r.get("new_dependency") == "review":
        return "dependency"
    return None


def _cycle_through(src: str, imports: dict[str, list[str]], inside) -> list[str] | None:
    """The shortest import cycle that starts and ends at `src`, keeping to files `inside` accepts, or None."""
    from collections import deque
    prev: dict[str, str] = {}
    queue: deque[str] = deque()
    for t in imports.get(src, []):
        if inside(t) and t not in prev:
            prev[t] = src
            queue.append(t)
    while queue:
        node = queue.popleft()
        if node == src:
            path, cur = [src], prev[src]
            while cur != src:
                path.append(cur)
                cur = prev[cur]
            return [src] + list(reversed(path[1:])) + [src]
        for t in imports.get(node, []):
            if inside(t) and t not in prev:
                prev[t] = node
                queue.append(t)
    return None


def boundary_problems(root: Path, rules: Any, changed: list[str]) -> list[str]:
    """`check_rules` without the index it read."""
    return check_rules(root, rules, changed)[0]


def check_rules(root: Path, rules: Any, changed: list[str]) -> tuple[list[str], dict[str, Any] | None]:
    """The verify floor's architecture check (config `architecture_rules`, policy a human sets), for the files
    the story changed, so an older violation does not block an unrelated story:

      {"name", "from", "not_to"}   an import from a `from` file into a `not_to` file (fnmatch globs) fails
      {"name", "no_cycle"}         an import cycle among `no_cycle` files that runs through a changed file fails
      {"name", "new_dependency": "review"}   judged by `new_dependencies`, not here

    A malformed rule list is itself a problem, never a silent pass. The imports are read from the tree now
    (`build`), never from the stored codemap.json: that file is trusted only for its `head`, and a script
    could write one stamped with HEAD that leaves a forbidden import out."""
    from fnmatch import fnmatch
    if not isinstance(rules, list) or any(_rule_kind(r) is None for r in rules):
        return [MALFORMED], None                          # no index was read
    data = build(root)
    imports = data["imports"]
    out = []
    for src in sorted(set(changed)):
        for r in rules:
            kind = _rule_kind(r)
            if kind == "forbidden" and fnmatch(src, r["from"]):
                bad = [t for t in imports.get(src, []) if fnmatch(t, r["not_to"])]
                out += [f"architecture rule {r['name']!r}: {src} imports {t}" for t in bad]
            elif kind == "cycle" and fnmatch(src, r["no_cycle"]):
                cycle = _cycle_through(src, imports, lambda p, g=r["no_cycle"]: fnmatch(p, g))
                if cycle:
                    out.append(f"architecture rule {r['name']!r}: import cycle {' -> '.join(cycle)}")
    return out, data


# ---------- freshness at a decision (A3) ----------
INDEX_NOTE = "codemap index "       # A3: `index_note`
STALE = ("the codebase index the architecture check read is not at the commit the floor judges (HEAD moved "
         "during the check, or it cannot be read); run verify again")


def stored_head(root: Path) -> str | None:
    """The `head` the stored codemap.json was built at, or None when it is missing or unreadable."""
    try:
        data = json.loads(path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    head = data.get("head") if isinstance(data, dict) else None
    return head if isinstance(head, str) and head else None


def index_note(root: Path, used: Any, stored: str | None, judged: str | None, *, decision: str) -> str:
    """A3: the freshness of the index a decision consumed, once per consumption. `fresh` when the stored
    codemap.json was already at HEAD, `rebuilt` when it was behind (or missing) and the decision read one
    built now; either way the index read (`used=`) is at the commit the decision judges (`head=`) and HEAD
    read again now. `stale` otherwise, or when any of them cannot be read (fail-closed): the failure."""
    def short(sha: Any) -> str:
        return sha[:12] if isinstance(sha, str) and sha else "none"
    try:
        head_used = used.get("head") if isinstance(used, dict) else None
        now = gitio.head(root)
        ok = bool(head_used) and head_used == judged == now
    except Exception:                                    # noqa: BLE001 - unreadable is stale, never fresh
        head_used, ok = None, False
    word = "stale" if not ok else ("fresh" if stored == head_used else "rebuilt")
    return (f"{INDEX_NOTE}{word} decision={decision} used={short(head_used)} stored={short(stored)} "
            f"head={short(judged)}")


# ---------- new dependencies ----------
# shortcut: names read with patterns from the common manifests below, not by each ecosystem's own resolver;
# a manifest of another kind adds nothing. Upgrade with a real parser when a product needs one.

_REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_PEP621 = re.compile(r"^dependencies\s*=\s*\[(.*?)\]", re.M | re.S)
_QUOTED_NAME = re.compile(r"[\"']\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_GO_REQ = re.compile(r"^\s*(?:require\s+)?([a-z0-9.-]+\.[a-z]{2,}/\S+)\s+v\S+", re.M)
_TOML_SECTION = re.compile(r"^\[([^\]]+)\]\s*$", re.M)


def _manifest_names(path: str, text: str) -> set[str]:
    name = posixpath.basename(path)
    if name == "package.json":
        try:
            data = json.loads(text)
        except ValueError:
            return set()
        return {k for sect in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
                for k in (data.get(sect) or {}) if isinstance(data.get(sect), dict)}
    if name.startswith("requirements") and name.endswith(".txt"):
        return {m[1].lower() for ln in text.splitlines()
                if not ln.strip().startswith(("#", "-")) and (m := _REQ_NAME.match(ln))}
    if name == "pyproject.toml":
        block = _PEP621.search(text)
        return {n.lower() for n in _QUOTED_NAME.findall(block[1])} if block else set()
    if name == "go.mod":
        return set(_GO_REQ.findall(text))
    if name == "Cargo.toml":
        out, section = set(), ""
        for ln in text.splitlines():
            if (m := _TOML_SECTION.match(ln)):
                section = m[1]
            elif section.endswith("dependencies") and (m := re.match(r"\s*([A-Za-z0-9_-]+)\s*=", ln)):
                out.add(m[1])
        return out
    return set()


def _is_manifest(path: str) -> bool:
    name = posixpath.basename(path)
    return name in ("package.json", "pyproject.toml", "go.mod", "Cargo.toml") or (
        name.startswith("requirements") and name.endswith(".txt"))


def new_dependencies(root: Path, base: str, changed: list[str]) -> list[str]:
    """`<manifest>: <name>` for each dependency a changed manifest names now and did not name at `base`."""
    out = []
    for path in sorted(p for p in set(changed) if _is_manifest(p)):
        try:
            now = (Path(root) / path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        before = gitio.out(root, "show", f"{base}:{path}") or ""
        out += [f"{path}: {n}" for n in sorted(_manifest_names(path, now) - _manifest_names(path, before))]
    return out


def impact(root: Path, paths: list[str]) -> dict[str, Any]:
    """A Blast-Radius suggestion for `paths`: the files that import them directly, and the tests of both."""
    data = load(root)
    given = sorted({posixpath.normpath(p) for p in paths})
    users = {d for p in given for d in data["dependents"].get(p, [])} - set(given)
    deps = sorted(u for u in users if not is_test_file(u))
    tests = sorted(({u for u in users if is_test_file(u)}
                    | {t for p in [*given, *deps] for t in data["tests"].get(p, [])}) - set(given))
    return {"paths": given, "dependents": deps, "tests": tests, "suggested": sorted({*given, *deps, *tests}),
            "head": data["head"]}
