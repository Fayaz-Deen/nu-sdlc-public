# Decision 0001: package `faylo` with pyproject.toml

Doc-Status: accepted 2026-09-19

## Context

`faylo/` is invoked as `python3 -m faylo` from product repos and, since the autonomy layer, from
Claude Code hooks installed by `faylo init` into each product repo's `.claude/settings.json`.
README.md documented `export PYTHONPATH=/path/to/faylo-sdlc` as the way to make it importable.
That works in an interactive shell where the variable is set, and silently fails everywhere else:
a hook subprocess, a CI job, a second machine. A hook that can't import `faylo` fails open by
design, which means the rule-1 backstop is simply absent there.

AGENTS.md rule 8: "Python 3.10+ and nothing else for `faylo`. No dependencies are added to it
without a decision record."

## Decision

Add a minimal `pyproject.toml` so the package can be installed with `pip install -e .` (or a plain
`pip install .`), exposing `python3 -m faylo` and a `faylo` console script from any directory.

This does not add a runtime dependency: `dependencies = []`, and `setuptools` is a build backend
that is never imported by `faylo/*.py`. The stdlib-only constraint on the package itself is
unchanged, and `faylo scan` / the tests continue to run from a bare checkout with no install.

`PYTHONPATH` remains a supported alternative for a bare checkout.

## Consequences

- `faylo init` hooks work in a product repo without any environment setup once the package is
  installed on that machine.
- `faylo/tests/` is not packaged (explicit `packages` list); it runs from the checkout.
- Version lives in two places (`pyproject.toml`, `faylo/__init__.py`); bump both.
- `.gitignore` gains `*.egg-info/`, `build/`, `dist/`.
