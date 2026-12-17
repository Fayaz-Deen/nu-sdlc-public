"""ACLs that grant write beyond the mode bits, for the state service's deployment checks (service.py).

macOS: `ls -lde` text, parsed. Linux: the `system.posix_acl_access` / `_default` xattrs, decoded. A path
whose ACL cannot be read is a problem, never assumed safe; a filesystem without xattrs has no ACL.
"""

from __future__ import annotations

import errno
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

# macOS ACL rights that change a file or a folder's entries (or the ACL and owner themselves)
MAC_WRITE_RIGHTS = frozenset(("write", "append", "delete", "add_file", "add_subdirectory", "delete_child",
                              "writeattr", "writeextattr", "writesecurity", "chown"))
_MAC_ENTRY = re.compile(r"\s*\d+: (\S+) (?:inherited )?(allow|deny) (\S+)\s*")


def parse_macos_acl(text: str, paths: list[str], owner: str) -> list[str]:
    """Problems from `ls -lde <paths>` output: every allow entry with a write right, except one for the
    state owner (`user:<owner>`). A path with no line of its own, or a line that is neither its mode line
    nor an ACL entry, is reported as unreadable. (`+` is not relied on: ls shows `@` when both exist.)"""
    out, current, seen = [], None, set()
    for line in text.splitlines():
        if not line.strip():
            continue
        if (m := _MAC_ENTRY.fullmatch(line)):
            if current is None:
                out.append(f"ACL line {line.strip()!r} belongs to no path: ACLs unreadable")
                continue
            who, kind, rights = m.groups()
            granted = sorted(MAC_WRITE_RIGHTS & set(rights.split(",")))
            if kind == "allow" and granted and who != f"user:{owner}":
                out.append(f"{current}: an ACL lets {who} {','.join(granted)}")
            continue
        current = max((p for p in paths if line.endswith(" " + p)), key=len, default=None)
        if current is None:
            out.append(f"unexpected `ls -lde` line {line[:120]!r}: ACLs unreadable")
        else:
            seen.add(current)
    return out + [f"{p}: its ACL could not be read" for p in paths if p not in seen]


ACL_USER, ACL_GROUP, ACL_WRITE = 0x02, 0x08, 0x02


ACL_GROUP_OBJ, ACL_MASK, ACL_OTHER = 0x04, 0x10, 0x20


def parse_posix_acl(blob: bytes, owner_uid: int, *, default: bool = False) -> list[str]:
    """Named entries with write in a `system.posix_acl_*` xattr (version 2: a u32 header, then entries
    of u16 tag, u16 perm, u32 id). A named user entry for the owner is not a problem. In a default ACL
    (`default=True`) write on the owning group, the mask or other is a problem too: files created later
    inherit it whatever the service's umask. Raises ValueError on a value it cannot parse: unknown is
    never safe."""
    if len(blob) < 4 or (len(blob) - 4) % 8 or struct.unpack_from("<I", blob)[0] != 2:
        raise ValueError("not a version 2 POSIX ACL")
    out = []
    inherited = {ACL_GROUP_OBJ: "group-obj", ACL_MASK: "mask", ACL_OTHER: "other"}
    for off in range(4, len(blob), 8):
        tag, perm, ident = struct.unpack_from("<HHI", blob, off)
        if not perm & ACL_WRITE:
            continue
        if tag == ACL_GROUP or (tag == ACL_USER and ident != owner_uid):
            out.append(f"{'user' if tag == ACL_USER else 'group'}:{ident}")
        elif default and tag in inherited:
            out.append(f"default {inherited[tag]}")
    return out


def acl_problems(paths: list[Path], uid: int) -> list[str]:
    """Every path whose ACL grants write to someone other than the owner, or whose ACL cannot be read."""
    if not paths:
        return []
    if sys.platform == "darwin":
        import pwd
        try:
            owner = pwd.getpwuid(uid).pw_name
        except KeyError:
            owner = str(uid)
        out = []
        names = [str(p) for p in paths]
        for i in range(0, len(names), 200):          # a bounded argv per `ls`
            chunk = names[i:i + 200]
            try:
                done = subprocess.run(["/bin/ls", "-lde", "--", *chunk], capture_output=True, text=True,
                                      timeout=60, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError) as e:
                out.append(f"`ls -lde` failed ({e!r}): ACLs unreadable")
                continue
            out += parse_macos_acl(done.stdout, chunk, owner)
        return out
    getxattr = getattr(os, "getxattr", None)
    if getxattr is None:
        return []                                    # no xattr support: no ACL
    out = []
    for p in paths:
        names = ("system.posix_acl_access", "system.posix_acl_default") if p.is_dir() else ("system.posix_acl_access",)
        for name in names:
            try:
                blob = getxattr(p, name, follow_symlinks=False)
            except OSError as e:
                if e.errno in (errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP):
                    continue                         # no ACL, or a filesystem without them
                out.append(f"{p}: its ACL could not be read ({e.strerror})")
                continue
            try:
                out += [f"{p}: a {name.rsplit('_', 1)[1]} ACL lets {w} write"
                        for w in parse_posix_acl(blob, uid, default=name.endswith("_default"))]
            except ValueError as e:
                out.append(f"{p}: its ACL could not be read ({e})")
    return out
