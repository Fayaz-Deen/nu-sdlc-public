# Installing nu-sdlc

Three steps: install the `nu-sdlc` command once per machine, make the skill and agents visible in
Claude Code, then initialise each product repo. The README's "Getting started" section continues
from step 3 into running the pipeline.

## Requirements

- Python 3.10 or newer. On macOS: `brew install python@3.12`.
- git.
- Claude Code, to run the pipeline. The `nu-sdlc` CLI itself has no runtime dependencies.
- pipx is optional. The installer uses it when present and falls back to `pip --user`.

## 1. Install the command (once per machine)

```bash
git clone https://github.com/Fayaz-Deen/nu-sdlc.git ~/nu-sdlc
```

```bash
~/nu-sdlc/scripts/install-global.sh
```

The script:

- picks the first Python on PATH that is 3.10 or newer;
- does an editable install, so the checkout stays the source of truth;
- puts `nu-sdlc` on PATH and adds `NU_SDLC_ASSETS` to your shell rc file, so `nu-sdlc init` finds the
  agents and skills from any directory;
- runs a smoke `nu-sdlc init` in a temp directory;
- runs `nu-sdlc install --user` (step 2).

Open a new terminal afterwards, or `source ~/.zshrc`.

Manual alternative: `pip install -e ~/nu-sdlc`, then set `NU_SDLC_ASSETS` to the checkout path
yourself (`agents/_docs/decision-0001-packaging.md`).

## 2. Make it visible in Claude Code

`nu-sdlc install --user` copies the `/nu-sdlc` skill, the knowledge skills and the `nu-*`
subagents into `~/.claude/`, where Claude Code looks in every repo. The installer already ran it.

Hooks are not installed user-wide, because they would guard every repo on the machine. They go
into each product repo in step 3. To have them everywhere anyway: `nu-sdlc install --user --hooks`.

## 3. Initialise a product repo

```bash
cd your-product
nu-sdlc init --product your-product
```

This creates `nu-sdlc/` (the delivery state) and installs the agents into `.claude/agents/`, the
skills into `.claude/skills/`, the architecture principles into `.claude/architecture-principles/`
(a repo's own `architecture-principles/<file>.md` wins), the stage registry beside the state, and the hooks into
`.claude/settings.json`. Existing hooks in that file are kept. Running it twice changes nothing.

Commit `.claude/` on the base branch yourself (or list it in `.gitignore`). A story never changes it:
the release check refuses a story whose branch changes anything under `.claude/` (hooks, agents,
skills, principles), so a story commit made with `git add -A` must not sweep up an uncommitted install.

For a repo that already has code, run `nu-sdlc adopt --product your-product` next (README, step 4).

## Updating

The install is editable, so pulling updates the `nu-sdlc` command itself:

```bash
git -C ~/nu-sdlc pull
```

The agents, skills, registry and hooks are **copies**. A change under `agents/` or `skills/` does
not reach Claude Code until the copies are refreshed:

```bash
nu-sdlc install --user
```

and in every product repo that was initialised:

```bash
cd your-product && nu-sdlc install
```

## Verify

```bash
nu-sdlc --help
```

In each product repo, after `init` and **before any agent session there**, enroll yourself and check:

```bash
nu-sdlc human enroll --name <you>
```

```bash
nu-sdlc human audit
```

```bash
nu-sdlc doctor
```

`doctor` must print `READY for supervised operation`. An agent that runs before anyone enrolls can
enroll itself. The full procedure: `docs/security/SUPERVISED-OPERATING-MODE.md`.

```bash
cd /tmp && python3 -c "import nu_sdlc; print(nu_sdlc.__file__)"
```

The second command must print a path inside the checkout. It matters because the hooks run
`python3 -m nu_sdlc`, not the `nu-sdlc` command: they use whichever `python3` is first on PATH.

In the checkout, the full check is:

```bash
~/nu-sdlc/scripts/validate.sh
```

It ends with `RESULT: 0 finding(s)` when everything is consistent.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `nu-sdlc: command not found` | The bin directory is not on PATH in this shell | Open a new terminal, or `source ~/.zshrc`. The installer printed the directory it used. |
| `No module named nu_sdlc` from `python3 -m nu_sdlc` | `nu_sdlc` was installed into a different Python (for example a pipx venv) than the `python3` first on PATH | `pip install -e ~/nu-sdlc` for that `python3`, or put the right Python first on PATH. `PYTHONPATH=~/nu-sdlc` works for one shell, but CI and apps started outside that shell will not see it. |
| Hooks block every push, commit, merge and MCP write | Same cause. When `nu_sdlc` cannot be imported the `PreToolUse` hook runs only its shell fallback: protected actions are blocked, ordinary edits and reads go on, and the session start prints one warning | Run the `import nu_sdlc` check above from the product repo. |
| `nu-sdlc status` warns "this python is 3.9…; nu-sdlc supports 3.10 and later" | The `python3` first on PATH (on macOS often `/usr/bin/python3`) is older than 3.10; the hooks run that one | Put a newer one first, e.g. `export PATH="/opt/homebrew/bin:$PATH"` in your shell rc file, open a new terminal, and check `python3 --version`. The Claude Code desktop app reads PATH when it starts: restart it. |
| `nu-sdlc init` finds no agents or skills | `NU_SDLC_ASSETS` is not set and the install is not editable | `export NU_SDLC_ASSETS=~/nu-sdlc`, or pass `--assets ~/nu-sdlc`. |
| Install is not editable | An old setuptools in the venv | The installer upgrades setuptools and retries. By hand: `python3 -m pip install -U "setuptools>=64"`, then re-run it. |
| Claude Code still shows old agent behaviour | The copies in `.claude/` are stale | Re-run the two commands under "Updating". |

## Uninstall

```bash
pipx uninstall nu-sdlc
```

or `python3 -m pip uninstall nu-sdlc` for a pip install. Then remove the two `nu-sdlc` lines the
installer added to your shell rc file. A product repo keeps its `nu-sdlc/` state and `.claude/`
copies until you remove them.
