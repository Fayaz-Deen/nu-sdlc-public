# Project adapter contract

An adapter connects nu-sdlc to something outside the repository. The core must work when any optional adapter is
absent. Today's adapters are code paths, not a plug-in system; a plug-in registry is not built because no second
implementation of any adapter exists yet (YAGNI).

## Rules every adapter follows

1. **Optional unless named here as required.** Absent means "not configured", never "passed".
2. **No state of its own.** Results go into the ledger through the CLI, with the commit they apply to.
3. **Outward acts are human-only.** Push, PR creation, deploy, publish: a human at a terminal, or refused.
4. **No secrets in config.** `mcp/*.json` use `${ENV_VAR}`; evidence notes never contain environment values
   (`test_the_evidence_note_names_no_environment_value`).
5. **Tested without the service.** Each adapter has a test for "service missing".

## Adapters today

| Adapter | Required | Code | Missing-service behaviour | Test |
|---|---|---|---|---|
| Git (local) | Yes | `gitio.py`, `branch.py` | `adopt` on a non-git folder refuses; floor needs a commit | `test_adopt_on_non_git_dir` |
| Build/test/lint/security commands | test: yes (or null by a human); others optional; sast/deps by tier | `profile.py`, `floor.py` | absent is "not configured"; required-and-absent fails the floor | `test_floor.py` |
| GitHub (`gh`) | No | `pr.py` | prints the steps, changes nothing | `test_without_gh_pr_open_prints_the_steps_and_changes_nothing` |
| Model provider | No (the CLI never calls one) | `usage.py` records what a runner reports | unknown cost stays unknown | `test_usage.py` |
| Design MCP (Stitch, Figma) | No | `mcp/`, `nu-ui-designer` | spec written from text | stage prompt |
| CI provider, deploy target, issue tracker, monitoring | Not built | — | — | — |

## Adding an adapter

Add the command or MCP config, a "missing service" test, and a row here. If it produces evidence, the evidence must
name the commit and be refused when stale, like `evidence.stale_reasons`.
