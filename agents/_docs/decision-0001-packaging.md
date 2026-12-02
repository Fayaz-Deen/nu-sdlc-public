# Decision 0001: package `nu-sdlc` with pyproject.toml

Doc-Status: accepted 2026-09-19

## Context

`nu_sdlc/` is invoked as `python3 -m nu_sdlc` from product repos and, since the autonomy layer, from
Claude Code hooks installed by `nu-sdlc init` into each product repo's `.claude/settings.json`.
README.md documented `export PYTHONPATH=/path/to/nu-sdlc` as the way to make it importable.
That works in an interactive shell where the variable is set, and silently fails everywhere else:
a hook subprocess, a CI job, a second machine. A hook that can't import `nu-sdlc` fails open by
design, which means the rule-1 backstop is simply absent there.

AGENTS.md rule 8: "Python 3.10+ and nothing else for `nu-sdlc`. No dependencies are added to it
without a decision record."

## Decision

Add a minimal `pyproject.toml` so the package can be installed with `pip install -e .` (or a plain
`pip install .`), exposing `python3 -m nu_sdlc` and a `nu-sdlc` console script from any directory.

This does not add a runtime dependency: `dependencies = []`, and `setuptools` is a build backend
that is never imported by `nu_sdlc/*.py`. The stdlib-only constraint on the package itself is
unchanged, and `nu-sdlc scan` / the tests continue to run from a bare checkout with no install.

`PYTHONPATH` remains a supported alternative for a bare checkout.

## Consequences

- `nu-sdlc init` hooks work in a product repo without any environment setup once the package is
  installed on that machine.
- `nu_sdlc/tests/` is not packaged (explicit `packages` list); it runs from the checkout.
- Version lives in two places (`pyproject.toml`, `nu_sdlc/__init__.py`); bump both.
- `.gitignore` gains `*.egg-info/`, `build/`, `dist/`.
