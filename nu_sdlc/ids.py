"""Collision-free, time-sortable ids: PREFIX-<8 chars time><4 chars random>, Crockford base32.

Sequential ids need a coordinator; two agents or two humans filing at once would collide.
A time prefix keeps listings chronological; the random tail makes parallel filing safe.
"""

from __future__ import annotations

import secrets
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford: no I, L, O, U

PREFIXES = {"epic": "EP", "story": "US", "review": "RV", "decision": "DC", "bug": "BG", "cr": "CR"}


def _b32(n: int, width: int) -> str:
    out = []
    for _ in range(width):
        out.append(_ALPHABET[n & 31])
        n >>= 5
    return "".join(reversed(out))


_last_ms = 0      # the time part of the last id this process made


def new_id(kind: str, *, now_ms: int | None = None) -> str:
    """Two ids made in the same millisecond by one process keep their order: the second takes the next
    millisecond. Ids sort by creation, and `next` hands stories out in that order; a random tail alone
    would put the second first half of the time."""
    global _last_ms
    if kind not in PREFIXES:
        raise ValueError(f"unknown artifact kind {kind!r}; known: {sorted(PREFIXES)}")
    if now_ms is None:
        ts = _last_ms = max(int(time.time() * 1000), _last_ms + 1)
    else:
        ts = now_ms
    # 8 base32 chars of milliseconds since 2024-01-01 covers ~34 years
    rel = max(0, ts - 1_704_067_200_000)
    return f"{PREFIXES[kind]}-{_b32(rel, 8)}{_b32(secrets.randbits(20), 4)}"


def is_id(s: str, kind: str | None = None) -> bool:
    if "-" not in s:
        return False
    p, body = s.split("-", 1)
    if kind is not None and p != PREFIXES[kind]:
        return False
    return p in PREFIXES.values() and len(body) == 12 and all(c in _ALPHABET for c in body)
