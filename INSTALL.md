# Installing faylo

Three steps: install the `faylo` command once per machine, make the skill and agents visible in
Claude Code, then initialise each product repo. The README's "Getting started" section continues
from step 3 into running the pipeline.

## Requirements

- Python 3.10 or newer. On macOS: `brew install python@3.12`.
- git.
- Claude Code, to run the pipeline. The `faylo` CLI itself has no runtime dependencies.
- pipx is optional. The installer uses it when present and falls back to `pip --user`.

## 1. Install the command (once per machine)

```bash
git clone https://github.com/Fayaz-Deen/ADLC.git ~/faylo-sdlc
```

```bash
~/faylo-sdlc/scripts/install-global.sh
```

The script:

- picks the first Python on PATH that is 3.10 or newer;
- does an editable install, so the checkout stays the source of truth;
- puts `faylo` on PATH and adds `FAYLO_ASSETS` to your shell rc file, so `faylo init` finds the
  agents and skills from any directory;
- runs a smoke `faylo init` in a temp directory;
- runs `faylo install --user` (step 2).

Open a new terminal afterwards, or `source ~/.zshrc`.

Manual alternative: `pip install -e ~/faylo-sdlc`, then set `FAYLO_ASSETS` to the checkout path
yourself (`agents/_docs/decision-0001-packaging.md`).

## 2. Make it visible in Claude Code

`faylo install --user` copies the `/faylo-sdlc` skill, the knowledge skills and the `faylo-*`
subagents into `~/.claude/`, where Claude Code looks in every repo. The installer already ran it.

Hooks are not installed user-wide, because they would guard every repo on the machine. They go
into each product repo in step 3. To have them everywhere anyway: `faylo install --user --hooks`.

## 3. Initialise a product repo

```bash
cd your-product
faylo init --product your-product
```

This creates `faylo-sdlc/` (the delivery state) and installs the agents into `.claude/agents/`, the
skills into `.claude/skills/`, the stage registry beside the state, and the hooks into
`.claude/settings.json`. Existing hooks in that file are kept. Running it twice changes nothing.

For a repo that already has code, run `faylo adopt --product your-product` next (README, step 4).

## Updating

The install is editable, so pulling updates the `faylo` command itself:

```bash
git -C ~/faylo-sdlc pull
```

The agents, skills, registry and hooks are **copies**. A change under `agents/` or `skills/` does
not reach Claude Code until the copies are refreshed:

```bash
faylo install --user
```

and in every product repo that was initialised:

```bash
cd your-product && faylo install
```

## Verify

```bash
faylo --help
```

```bash
cd /tmp && python3 -c "import faylo; print(faylo.__file__)"
```

The second command must print a path inside the checkout. It matters because the hooks run
`python3 -m faylo`, not the `faylo` command: they use whichever `python3` is first on PATH.

In the checkout, the full check is:

```bash
~/faylo-sdlc/scripts/validate.sh
```

It ends with `RESULT: 0 finding(s)` when everything is consistent.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `faylo: command not found` | The bin directory is not on PATH in this shell | Open a new terminal, or `source ~/.zshrc`. The installer printed the directory it used. |
| `No module named faylo` from `python3 -m faylo` | `faylo` was installed into a different Python (for example a pipx venv) than the `python3` first on PATH | `pip install -e ~/faylo-sdlc` for that `python3`, or put the right Python first on PATH. `PYTHONPATH=~/faylo-sdlc` works for one shell, but CI and apps started outside that shell will not see it. |
| Hooks never block anything | Same cause. The `PreToolUse` hook fails open when `faylo` cannot be imported, so a broken install is silent | Run the `import faylo` check above from the product repo. |
| `faylo init` finds no agents or skills | `FAYLO_ASSETS` is not set and the install is not editable | `export FAYLO_ASSETS=~/faylo-sdlc`, or pass `--assets ~/faylo-sdlc`. |
| Install is not editable | An old setuptools in the venv | The installer upgrades setuptools and retries. By hand: `python3 -m pip install -U "setuptools>=64"`, then re-run it. |
| Claude Code still shows old agent behaviour | The copies in `.claude/` are stale | Re-run the two commands under "Updating". |

## Uninstall

```bash
pipx uninstall faylo-sdlc
```

or `python3 -m pip uninstall faylo-sdlc` for a pip install. Then remove the two `faylo` lines the
installer added to your shell rc file. A product repo keeps its `faylo-sdlc/` state and `.claude/`
copies until you remove them.
