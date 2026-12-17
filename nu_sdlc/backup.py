"""Backup of the state folder (nu-sdlc/: artifacts, config.json, the ledger), and the check of one.

`create` copies every regular file of the state folder into a new folder

    <dest>/nu-sdlc-backup-<UTC time>-<random>/
        MANIFEST.json      format, time, product, ledger_id, the ledger's chain head, line count and
                           sha256, and the sha256 and size of every file copied
        nu-sdlc/...        the copy, same relative paths

while it holds the ledger's and config's locks, so a concurrent `nu-sdlc log` cannot tear the copy.
It is built under a hidden `.partial` name and renamed whole: a crash leaves no half backup under the
real name. It writes nothing into the repository (no ledger event): a backup is a read of the state.

`verify` re-hashes every file against the manifest, refuses a file the manifest does not list (and a
listed one that is missing or not a regular file), re-walks the copied ledger's hash chain from the
copy's own config.json, and checks the head against the manifest (and against `--expect-head`, a head
the operator recorded somewhere else when the backup was taken: the manifest itself is not signed, so a
writer of the backup folder can rewrite it consistently). With the current repository it also says how
the backup's ledger relates to the live one (same, behind, ahead, diverged, another project), which is
what decides whether a restore would drop history.

There is no restore command on purpose: a restore can rewind the ledger, and rewinding the record of
human authorizations is a human's decision taken outside the agent's tools
(docs/platform/BACKUP-AND-RECOVERY.md)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import stat
import time
from pathlib import Path
from typing import Any

from . import artifacts, locks, memory

FORMAT = "nu-sdlc-backup/1"
MANIFEST = "MANIFEST.json"
STATE = artifacts.STATE_DIR          # the copy's folder inside a backup: the same name as in a repository
LEDGER = ".ledger/events.jsonl"
PREFIX = "nu-sdlc-backup-"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _walk(top: Path) -> tuple[list[str], list[str]]:
    """(regular files, other entries) under `top`, relative POSIX paths, sorted. Symbolic links are
    never followed: a link in the state folder is reported, not copied."""
    files, other = [], []
    for d, dirs, names in os.walk(top, followlinks=False):
        base = Path(d)
        for n in list(dirs):
            if (base / n).is_symlink():
                other.append((base / n).relative_to(top).as_posix())
                dirs.remove(n)
        for n in names:
            p = base / n
            rel = p.relative_to(top).as_posix()
            (files if stat.S_ISREG(os.lstat(p).st_mode) else other).append(rel)
    return sorted(files), sorted(other)


def _ledger_facts(data: bytes, genesis: str) -> dict[str, Any]:
    r = memory.chain_of(data, genesis)
    return {"path": LEDGER, "head": r["head"], "chained": r["chained"], "legacy": r["legacy"],
            "lines": sum(1 for ln in data.split(b"\n") if ln.strip()), "sha256": _sha(data), "size": len(data),
            "problems": r["problems"]}


def create(root: Path, dest: Path) -> dict[str, Any]:
    """Copy the state folder of `root` into a new backup under `dest`; returns the manifest with `path`."""
    sr = artifacts.state_root(Path(root)).resolve()
    if not (sr / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {Path(root).resolve()}; nothing to back up")
    dest = Path(dest).expanduser().resolve()
    if _inside(dest, sr):
        raise SystemExit(f"{dest} is inside the state folder {sr}: a backup there would copy itself and be "
                         "lost with the folder. Choose a folder outside it (better: outside the repository)")
    artifacts.refuse_protected_output(dest)
    dest.mkdir(parents=True, exist_ok=True)
    name = f"{PREFIX}{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{secrets.token_hex(3)}"
    tmp = dest / f".{name}.partial"
    tmp.mkdir()
    try:
        files: dict[str, dict[str, Any]] = {}
        # the ledger's and config's writers take these locks; nothing else in the state folder is
        # written outside one of them in a way that matters to the chain (index.md is regenerated)
        # config first: `profile detect` logs (events) while it holds config, so the other order deadlocks
        with locks.locked(root, "config"), locks.locked(root, "events"):
            found, skipped = _walk(sr)
            for rel in found:
                data = (sr / rel).read_bytes()
                out = tmp / STATE / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                with open(out, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(out, stat.S_IMODE(os.lstat(sr / rel).st_mode))
                files[rel] = {"sha256": _sha(data), "size": len(data)}
        cfg_path = tmp / STATE / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        ledger_bytes = (tmp / STATE / LEDGER).read_bytes() if LEDGER in files else b""
        manifest = {
            "format": FORMAT, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": str(sr), "product": cfg.get("product"), "ledger_id": cfg.get("ledger_id"),
            "ledger": _ledger_facts(ledger_bytes, memory.genesis_of(cfg_path)),
            "files": files, "skipped": skipped,
        }
        (tmp / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        final = dest / name
        os.replace(tmp, final)
    except BaseException:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {**manifest, "path": str(final)}


def _relation(backup_ledger: bytes, backup_lid: Any, root: Path) -> dict[str, Any]:
    """How the backup's ledger stands to the live one of `root`: what a restore would do to history."""
    sr = artifacts.state_root(Path(root))
    live_lid = None
    with contextlib.suppress(OSError, ValueError, AttributeError):
        live_lid = json.loads((sr / "config.json").read_text(encoding="utf-8")).get("ledger_id")
    p = sr / LEDGER
    live = p.read_bytes() if p.is_file() else None
    out: dict[str, Any] = {"live_ledger": str(p)}
    lines = lambda b: sum(1 for ln in b.split(b"\n") if ln.strip())  # noqa: E731
    if live_lid and backup_lid and live_lid != backup_lid:
        out.update(relation="other-project",
                   meaning="the backup's ledger_id is not this repository's: it is another project's state")
    elif live is None:
        out.update(relation="no-live-ledger", meaning="there is no live ledger: a restore loses nothing")
    elif live == backup_ledger:
        out.update(relation="same", meaning="the live ledger is byte-for-byte the backup's")
    elif live.startswith(backup_ledger):
        out.update(relation="behind", dropped_lines=lines(live) - lines(backup_ledger),
                   meaning="the live ledger extends the backup's: restoring it would DROP the later events "
                           "(a rewind; human-only, see BACKUP-AND-RECOVERY.md)")
    elif backup_ledger.startswith(live):
        out.update(relation="ahead", missing_lines=lines(backup_ledger) - lines(live),
                   meaning="the backup's ledger extends the live one: the live ledger was cut back since; "
                           "restoring the backup's ledger recovers the missing events")
    else:
        out.update(relation="diverged",
                   meaning="neither ledger is a prefix of the other: the live one was edited or the backup is "
                           "of another history; restoring would replace history, not extend it")
    out["checkpoint"] = _checkpoint(root, backup_ledger)
    return out


def _checkpoint(root: Path, backup_ledger: bytes) -> str:
    """What this machine's human store says (unkeyed, so informational): would the restored ledger
    still start with what the last keyed check saw? If not, every human-only command refuses after the
    restore until that checkpoint is dealt with (BACKUP-AND-RECOVERY.md)."""
    from . import human
    try:
        cps = human._store().get(human._CHECKPOINTS)
    except SystemExit:
        return "store-unreadable"
    cp = cps.get(human._repo_key(Path(root))) if isinstance(cps, dict) else None
    if not isinstance(cp, dict) or type(cp.get("length")) is not int or not isinstance(cp.get("sha256"), str):
        return "none"
    n = cp["length"]
    return "holds" if len(backup_ledger) >= n and _sha(backup_ledger[:n]) == cp["sha256"] else "would-trip"


def verify(archive: Path, root: Path | None = None, expect_head: str | None = None) -> dict[str, Any]:
    """{"ok": bool, "problems": [...], "ledger": {...}, "files": n, ...}; with `root`, also `current`
    (how the backup's ledger stands to that repository's live one)."""
    archive = Path(archive).expanduser()
    problems: list[str] = []
    out: dict[str, Any] = {"archive": str(archive), "problems": problems}
    try:
        manifest = json.loads((archive / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append(f"{MANIFEST} cannot be read ({e})")
        out["ok"] = False
        return out
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        problems.append(f"{MANIFEST}: not a {FORMAT} manifest")
        out["ok"] = False
        return out
    listed = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    if not listed:
        problems.append(f"{MANIFEST} lists no files")
    state = archive / STATE
    for rel, meta in sorted(listed.items()):
        parts = Path(rel).parts
        if Path(rel).is_absolute() or ".." in parts or not parts:
            problems.append(f"{rel}: not a relative path inside the backup")
            continue
        p = state / rel
        if not p.exists() and not p.is_symlink():
            problems.append(f"{rel}: listed in the manifest, missing from the backup")
            continue
        if not stat.S_ISREG(os.lstat(p).st_mode):
            problems.append(f"{rel}: not a regular file (a link or a folder) in the backup")
            continue
        data = p.read_bytes()
        if not isinstance(meta, dict) or _sha(data) != meta.get("sha256") or len(data) != meta.get("size"):
            problems.append(f"{rel}: its sha256 or size is not the manifest's (changed since the backup)")
    if state.is_dir():
        found, other = _walk(state)
        for rel in found + other:
            if rel not in listed:
                problems.append(f"{rel}: in the backup but not in the manifest (added after the backup)")
    else:
        problems.append(f"{STATE}/: the backup holds no state folder")
    for need in ("config.json", LEDGER):
        if need not in listed:
            problems.append(f"{need}: the backup does not hold it (a state folder needs it)")
    ledger_bytes = (state / LEDGER).read_bytes() if (state / LEDGER).is_file() else b""
    facts = _ledger_facts(ledger_bytes, memory.genesis_of(state / "config.json"))
    out["ledger"] = facts
    problems += [f"backup ledger chain: {x}" for x in facts["problems"]]
    want = manifest.get("ledger") if isinstance(manifest.get("ledger"), dict) else {}
    for key in ("head", "lines", "chained", "sha256"):
        if want.get(key) != facts[key]:
            problems.append(f"backup ledger {key}: the manifest says {want.get(key)!r}, the copy has {facts[key]!r}")
    if expect_head and expect_head != facts["head"]:
        problems.append(f"backup ledger head {facts['head']} is not the expected {expect_head} "
                        "(the backup, manifest included, was replaced or rewritten)")
    if root is not None:
        out["current"] = _relation(ledger_bytes, manifest.get("ledger_id"), Path(root))
    out.update(ok=not problems, files=len(listed), created=manifest.get("created"),
               product=manifest.get("product"), ledger_id=manifest.get("ledger_id"))
    return out
