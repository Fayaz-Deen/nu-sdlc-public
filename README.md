# faylo-sdlc

A delivery operating system for AI-assisted engineering. Designed and built in-house.

Scripts decide state. Agents write prose and code. Humans sign the decisions that matter.

| Part | Where | What |
| --- | --- | --- |
| faylo-core | `faylo/` | Stdlib-only Python: ids, index, status transitions, executable acceptance criteria, tiers, decisions, gate. 25 tests. |
| Seats | `seats/` | Engineering, QA, Product (build); Architect, Security (consult) |
| Grounding | `business-context/`, `architecture-principles/` | What PRDs cite and what the Architect rules against |
| Agents and skills | `agents/`, `skills/` | The 28 role definitions and 21 knowledge modules the pipeline draws on |
| Rules | `AGENTS.md`, `CLAUDE.md` | What every agent must and must not do here |

## Use it on a product

```
export PYTHONPATH=/path/to/faylo-sdlc
cd your-product
python3 -m faylo init
python3 -m faylo new epic "Feature"
python3 -m faylo new story "Slice" --epic EP-... --tier async-review --ac "Given/When/Then" --verify "shell npm test"
python3 -m faylo verify run US-...
python3 -m faylo gate            # before every commit
python3 -m faylo gate --release  # before a tag
```

`python3 -m faylo --help` lists everything. Tests: `python3 -m pytest faylo/tests`.
