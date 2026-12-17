#!/usr/bin/env python3
"""Run one shard of the test suite: `python3 scripts/test-shard.py <k> <n> [pytest args...]`.

The suite is collected once, and the test ids, in collection order, are cut into <n> contiguous
slices of about equal expected time (per-file times from scripts/test-durations.json, measured on a
full run; a file it does not list counts 1 s per test). Contiguous slices keep a file's tests together,
so its fixtures are set up once or twice, while a long file (test_evals.py) still spreads over several
shards. Every collected test runs in exactly one shard: the n shards together are the whole suite.
`--list` prints the shard's ids instead of running them. Stdlib only, like the package."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def collect() -> list[str]:
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "nu_sdlc/tests"],
                       cwd=ROOT, capture_output=True, text=True)
    ids = [line for line in p.stdout.splitlines() if "::" in line and not line.startswith(" ")]
    if p.returncode != 0 or not ids:
        sys.stdout.write(p.stdout + p.stderr)
        raise SystemExit(f"collection failed (exit {p.returncode}, {len(ids)} tests)")
    return ids


def slices(ids: list[str], n: int) -> list[list[str]]:
    per_file: dict[str, int] = {}
    for i in ids:
        f = i.split("::", 1)[0]
        per_file[f] = per_file.get(f, 0) + 1
    try:
        secs = json.loads((ROOT / "scripts" / "test-durations.json").read_text())
    except (OSError, ValueError):
        secs = {}
    weight = [secs.get(i.split("::", 1)[0], per_file[i.split("::", 1)[0]]) / per_file[i.split("::", 1)[0]]
              for i in ids]
    total = sum(weight)
    out: list[list[str]] = [[] for _ in range(n)]
    acc, k = 0.0, 0
    for i, w in zip(ids, weight):
        if k < n - 1 and acc + w / 2 > total * (k + 1) / n:
            k += 1
        out[k].append(i)
        acc += w
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2 or not (argv[0].isdigit() and argv[1].isdigit()) or not 0 <= int(argv[0]) < int(argv[1]):
        raise SystemExit(__doc__)
    k, n, rest = int(argv[0]), int(argv[1]), argv[2:]
    mine = slices(collect(), n)[k]
    if rest[:1] == ["--list"]:
        print("\n".join(mine))
        return 0
    print(f"shard {k + 1}/{n}: {len(mine)} tests", flush=True)
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", *rest, *mine],
                          cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
