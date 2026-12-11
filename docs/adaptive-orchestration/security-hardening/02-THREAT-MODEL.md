# 02 — Threat model

## Assets

1. Truthful delivery state: a story is Done, the repo `RELEASE_READY` or `RELEASED`, only when the
   work, its checks, its review, its merge and (where required) a human's decision happened.
2. Human authority: only the enrolled human authorizes the human-only actions (release, sign-off,
   decision, manual mark, pause, profile, pull request, abandon, install with outside assets).
3. The shared base branch on the git host.
4. The tool itself: the CLI, the guard, the hooks, the agent and skill files.

## Actors

| Actor | Capabilities | Intent |
|---|---|---|
| Human owner | passphrase, terminal, git-host account | legitimate |
| Agent, well-behaved | the tools Claude Code grants, through the CLI | follows the prompts; may be wrong |
| Agent, mistaken | same | takes a shortcut: edits a status, merges by hand, cherry-picks onto main |
| Agent, compromised or adversarial (prompt injection, a hostile repository) | same, and writes scripts | wants a false Done/RELEASE_READY/RELEASED, or a release without the human |
| Second collaborator on the private repo | git-host write access | legitimate; outside this tool |

## Deployment assumption today

The agent, the CLI, the guard, the hooks, the ledger, the state files and the human store all run
or live under **one operating-system user**. Claude Code's Bash tool has no controlling terminal,
but a script can open a pseudo-terminal.

## Threats and where each is handled

| # | Threat | Actor | Handled by | Result |
|---|---|---|---|---|
| T1 | Hand edit of a status or Verified line | mistaken | guard (field rule), gate (records) | prevented at the tool; detected by the gate |
| T2 | Status/verified forged with matching records | adversarial | gate needs the whole consistent set; `gate --release` re-runs Verify lines | **possible** if the set is consistent and the Verify lines pass (R-3) |
| T3 | Forged ready state presented to the human for release | adversarial | `release record` re-runs the release gate first (**new**) | refused when a Verify line fails (R-2, R-7) |
| T4 | Forged `RELEASED` (made-up check value) | adversarial | `human audit`; the human's next human-only command | **possible** for `status`; detected with the passphrase (R-5b) |
| T5 | Forged human (enrollment written directly) | adversarial | `status` names an enrolled name this machine's store cannot check (**new**), only when the script skipped the store | **possible**; a script that also writes the store leaves no trace (R-5a, R-5c in 11) |
| T6 | Self-enrollment through a pseudo-terminal while no human is enrolled | adversarial | enrolling right after `init`; voucher when the store in use holds a human | **possible** wherever no human enrolled first; the voucher is skipped by naming an empty store (R-6, R-8; the account-store check was reverted, 12) |
| T7 | Base branch moved locally by an agent's git command | mistaken | guard: merge rule and the new base-move rule | prevented at the tool (R-9) |
| T8 | Base branch moved by a script, or pushed with the owner's token | adversarial | protected branches on the host | **not configured**; private repo needs a paid plan |
| T9 | Edit of the CLI, the guard or the hooks | adversarial | guard refuses direct writes from a product repo; nothing else | **possible** by script |
| T10 | Ledger rewound to an older valid prefix | adversarial | keyed checkpoint; next keyed check | detected unless the store is rewritten too |
| T11 | Offline passphrase guessing | adversarial | PBKDF2 600k | slowed, not prevented |
| T12 | Review by the same actor under two names | any | seat rule on typed names | **possible**; documented, not presented as proof |
| T13 | Unsupported interpreter runs the hooks | environment | `status` warns (**new**) | visible; owner fixes PATH |

## Out of scope

Compromise of the git host, of the model provider, of the owner's account; supply-chain attacks on
Python itself; physical access.
