#!/usr/bin/env python3
"""Mutation testing for nu-sdlc's critical validation paths (gap G16), standard library only.

A test suite that passes says the tested cases work; it does not say the tests would notice a broken
control. This script breaks the controls on purpose, one small change at a time, and runs the tests
that guard each one. A mutant the tests still pass is a hole in the tests ("survived").

It never touches the checkout: every mutant is written into a throwaway copy of the repository, and
pytest runs there with that copy first on the import path (tests/conftest.py puts the copy's root
first; PYTHONPATH carries it into subprocesses). Run it with a python that has pytest and does NOT
have nu-sdlc installed in editable mode, or the installed package may be imported instead of the copy.

Mutation operators, applied inside the named functions only:

    ==  <->  !=      <  <->  >=      >  <->  <=      in  <->  not in      is  <->  is not
    and <->  or      not x  ->  x     True <-> False

Usage:
    python3 scripts/mutation.py [--target module:function ...] [--max N] [--json out.json] [--list]

With no --target, every entry of TARGETS runs. Exit 0 when no mutant survived, 1 otherwise, 2 when
the unmutated baseline fails (then no result means anything).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# module (path under nu_sdlc/), function, the test files that guard it
TARGETS: list[tuple[str, str, list[str]]] = [
    ("memory.py", "chain_report", ["test_ledger_chain.py"]),
    ("profile.py", "policy_problems", ["test_policy_clone.py", "test_signed_policy.py"]),
    ("profile.py", "_recorded", ["test_policy_clone.py", "test_signed_policy.py"]),
    ("profile.py", "_producible", ["test_policy_clone.py"]),
    ("floor.py", "missing_security_checks", ["test_floor.py"]),
    ("floor.py", "weakened_tests", ["test_floor.py", "test_adversarial_integrity.py"]),
    ("floor.py", "release_problems", ["test_floor.py", "test_completion.py", "test_evidence.py"]),
    ("human.py", "_auth_events", ["test_human_auth.py"]),
    ("human.py", "human_record", ["test_human_auth.py", "test_human_boundary.py", "test_state_guards.py"]),
    ("_hooks/block_handwritten_state.py", "_tier_loosened", ["test_hooks_block.py", "test_guard_probes.py"]),
    ("_hooks/block_handwritten_state.py", "_carries_protected", ["test_hooks_block.py", "test_guard_probes.py"]),
    ("_hooks/block_handwritten_state.py", "_changes_remote", ["test_hooks_block.py", "test_guard_probes.py"]),
    ("_hooks/block_handwritten_state.py", "_decide_write", ["test_hooks_block.py", "test_guard_probes.py", "test_reviews.py", "test_guard_fields.py",
                                                         "test_adversarial_integrity.py"]),
]

_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
         ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
_IGNORE = shutil.ignore_patterns(".git", ".claude", ".pytest_cache", "__pycache__", "build", "*.egg-info",
                                 ".results", "node_modules")


def _function(tree: ast.Module, name: str) -> ast.AST:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise SystemExit(f"no function {name}")


def sites(source: str, func: str) -> list[tuple[int, str]]:
    """(index, description) of every mutation inside `func`, in a fixed walk order."""
    tree = ast.parse(source)
    out = []
    for i, (node, kind, k) in enumerate(_walk(_function(tree, func))):
        out.append((i, f"line {node.lineno}: {kind}"))
    return out


def _walk(fn: ast.AST):
    for node in ast.walk(fn):
        if isinstance(node, ast.Compare):
            for k, op in enumerate(node.ops):
                if type(op) in _SWAP:
                    yield node, f"{type(op).__name__} -> {_SWAP[type(op)].__name__}", k
        elif isinstance(node, ast.BoolOp):
            yield node, f"{type(node.op).__name__} -> {'Or' if isinstance(node.op, ast.And) else 'And'}", 0
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield node, "drop not", 0
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            yield node, f"{node.value} -> {not node.value}", 0


class _Drop(ast.NodeTransformer):
    def __init__(self, target):
        self.target = target

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        return node.operand if node is self.target else node


def mutate(source: str, func: str, index: int) -> str:
    tree = ast.parse(source)
    node, kind, k = list(_walk(_function(tree, func)))[index]
    if isinstance(node, ast.Compare):
        node.ops[k] = _SWAP[type(node.ops[k])]()
    elif isinstance(node, ast.BoolOp):
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif isinstance(node, ast.UnaryOp):
        tree = _Drop(node).visit(tree)
    else:
        node.value = not node.value
    return ast.unparse(ast.fix_missing_locations(tree))


def _pytest(copy_root: Path, tests: list[str], timeout: int) -> tuple[str, float, str]:
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    env["PYTHONPATH"] = str(copy_root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"      # no .pyc of a mutant can outlive it (mtime-based caches)
    env.pop("PYTHONPYCACHEPREFIX", None)      # nor be read back from a cache shared with other runs
    # its own temp root: pytest prunes old pytest-N folders under the shared one, so a test suite running
    # at the same time could delete a folder a test here still uses (seen as a false baseline failure)
    cmd = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
           f"--basetemp={copy_root.parent / 'pytest-tmp'}",
           *[f"nu_sdlc/tests/{t}" for t in tests]]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=copy_root, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", time.monotonic() - t0, ""
    tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-15:])
    # pytest: 0 all passed, 1 a test failed; anything else (collection or usage error) is not a kill
    return {0: "passed", 1: "failed"}.get(p.returncode, f"error rc={p.returncode}"), time.monotonic() - t0, tail


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target", action="append", help="module:function (module as in TARGETS)")
    ap.add_argument("--max", type=int, default=0, help="at most N mutants per target (0: all)")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--json")
    ap.add_argument("--list", action="store_true", help="print the mutation sites and stop")
    a = ap.parse_args(argv)
    targets = [t for t in TARGETS if not a.target or f"{t[0]}:{t[1]}" in a.target]
    if a.target and len(targets) != len(a.target):
        raise SystemExit(f"unknown target; known: {', '.join(f'{m}:{f}' for m, f, _ in TARGETS)}")
    if a.list:
        for mod, func, _ in targets:
            for i, what in sites((ROOT / "nu_sdlc" / mod).read_text(encoding="utf-8"), func):
                print(f"{mod}:{func} #{i} {what}")
        return 0
    tmp = Path(tempfile.mkdtemp(prefix="nu-sdlc-mutation-"))
    work = tmp / "repo"
    shutil.copytree(ROOT, work, ignore=_IGNORE)
    results, base = [], {}
    try:
        for mod, func, tests in targets:
            key = tuple(tests)
            if key not in base:
                base[key], _, tail = _pytest(work, tests, a.timeout)
                if base[key] != "passed":
                    print(f"BASELINE {base[key]} for {', '.join(tests)}: fix the tests first\n{tail}")
                    return 2
            path = work / "nu_sdlc" / mod
            original = path.read_text(encoding="utf-8")
            found = sites(original, func)
            for i, what in found[: a.max or None]:
                path.write_text(mutate(original, func, i), encoding="utf-8")
                outcome, secs, _ = _pytest(work, tests, a.timeout)
                verdict = {"passed": "survived", "failed": "killed"}.get(outcome, "error")
                results.append({"target": f"{mod}:{func}", "site": i, "mutation": what, "verdict": verdict,
                                "outcome": outcome, "seconds": round(secs, 1)})
                print(f"{verdict:8} {mod}:{func} #{i} {what} ({outcome}, {secs:.0f}s)", flush=True)
            path.write_text(original, encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    killed = sum(r["verdict"] == "killed" for r in results)
    errors = sum(r["verdict"] == "error" for r in results)
    survived = len(results) - killed - errors
    print(f"mutation score: {killed}/{len(results)} killed; {survived} survived; {errors} error(s) "
          "(a collection error or a timeout is not counted as a kill)")
    if a.json:
        Path(a.json).write_text(json.dumps({"results": results, "killed": killed, "survived": survived,
                                            "errors": errors, "total": len(results)}, indent=1) + "\n",
                                encoding="utf-8")
    return 0 if killed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
