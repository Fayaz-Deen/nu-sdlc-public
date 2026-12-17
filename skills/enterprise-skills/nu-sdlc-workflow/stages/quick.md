# Quick — a small request, on the short path

`/nu-sdlc quick "<request>"` skips Stages 02 to 06, 08 and 09: no BRD, PRD, FRD, architecture
document, ticket mapping or plan is written. Stage 07 runs for a story whose ticket `ui_surface` is
true, before Stage 10 (`stages/07-design.md`). It does not skip the tier, the security review, the
code review, the verify floor, the release gate or the sign-off. The ledger records a quick story
like any other.

When the repo has source code and no `nu-sdlc/baseline.json`, run Stage 00 first
(`stages/00-adopt.md`), as `start` does.

## The fit check

A request is quick only when every line holds. A line that you cannot show to hold from the
request and the code fails.

1. It fits in at most 3 stories. Each story changes one page, one screen, one endpoint, one
   function or module, or text, style or configuration that is not security, access, CI or
   infrastructure. A change that is none of these fails.
2. It adds no data store and changes no schema.
3. It adds or changes no shared contract: an API, an event or a schema that code outside this
   repo calls. It adds no public endpoint.
4. It adds or changes no sign-in flow and no payment flow, and it adds no infrastructure.

"Small" stays a judgment: the CLI does not measure the size of a change. What the CLI checks against
the real diff, at the verify floor: every path the story changed, against `not_quick_paths` and
`sensitive_paths` in `config.json` (migrations, schema, infrastructure, workflows, shared contracts,
sign-in, sessions, tokens, payments, personal data). A match fails the floor and defers one decision
that lists the paths; a human's answer "a human accepts it as quick" covers only the paths it
listed, and a later, different path asks again. A story whose changed paths cannot be measured
fails the floor. A `nu-sdlc fit` record that says it fits, after one that said it does not, is a
human's: the command asks for the passphrase at a terminal.

A request that fails a line is not quick: it goes through the full pipeline from Stage 01. Size
decides the lane; risk decides the tier. A quick request may touch personal data, public client
commerce logic or data that leaves the system of record; the story that does is opened at
`hard-gate` (below).

## How the lane is chosen

The fit check decides the lane. The tool asks no question about the lane.

- `/nu-sdlc quick "<request>"`: a human asked for the quick lane. The fit check still has to hold.
- `/nu-sdlc start "<request>"`, when no epic matches the request yet, the request is not a Stage 13
  finding and `--full` was not given: run the scope step below. When every line holds, say in one
  line that the quick lane is taken and what made each line hold, and go on here. The same holds
  when nobody is at the keyboard.
- `/nu-sdlc start --full "<request>"`: a human chose the full pipeline. No scope step; go to
  Stage 01.

## Scope, before anything is opened

Invoke `nu-prd-creator` with the request, the relevant `business-context/` files and, when
present, `artifacts/00-adopt/as-is-*.md`, and say that this is the quick workflow. It writes no
document and opens nothing. It reads the code and returns in its reply: the fit check line by
line, the stories to open (at most 3 stories; for each a title, a body, the files it changes, the
EARS criteria and their `Verify:` commands, and whether it touches personal data, public client
commerce logic or data leaving the system of record), and **at most 4 questions** that only a
human can answer, each with options and the interview area it belongs to.

When a line fails, or cannot be shown to hold, or a fourth story is needed, open nothing:

- From `/nu-sdlc start`: log nothing under `quick`. Say in one line which line failed, and go to
  Stage 01 (`stages/01-clarify.md`).
- From `/nu-sdlc quick`: `nu-sdlc log quick nu-prd-creator "" deferred --note "not quick: <the line>"`,
  tell the human to run `/nu-sdlc start --full "<request>"`, and stop.

## Open the epic and the stories

`nu-sdlc new epic "<request>" --field Origin=quick` and use the id it prints as `<EP-id>`. The
command writes the epic's `Origin: quick` field; never write it by hand, and never use this field
for a request that failed the fit check.

```
nu-sdlc log quick nu-prd-creator <EP-id> started
nu-sdlc fit <EP-id> --small yes|no --no-data-store yes|no --no-shared-contract yes|no \
    --no-signin-payment-infra yes|no --by nu-prd-creator --note "lane chosen by <the command | the fit check>"
```

Answer each line as `nu-prd-creator` showed it. A story of a quick epic is refused without a record
that holds on all four lines.

Ask the human the questions, one question per message, and record each answer:

`nu-sdlc interview record <EP-id> --area <area> --q "<question>" --a "<answer>"`

This replaces the Stage 01 interview, and `nu-sdlc interview close` is not required for an epic
with `Origin: quick`. The answers are a record, not a basis: no read-back confirms them, so
`nu-sdlc decision decide` refuses an answer of a quick epic. A decision of a quick epic is
answered from a context file or by a human.

Open each story from the reply:

```
nu-sdlc new story "<title>" --epic <EP-id> --tier async-review \
    --body "<what changes, and where>" \
    --ac "When <trigger>, the <system> shall <response>" --verify "shell <command that fails today>" \
    [--field Depends-On=US-...]
```

- One story per part that can be released on its own.
- A part that touches personal data, public client commerce logic or data leaving the system of
  record is its own story, opened with `--tier hard-gate`, so that its tier does not hold the rest.
- The CLI refuses `--tier autonomous` under a quick epic, and a fourth story.
- `manual` as a `--verify` only when no command can decide the criterion.
- A `shell` check fails on the code as it is today: the verify floor runs it on the story's start
  commit, and one that already passes there raises the story to hard-gate.
- A question the human did not answer is deferred on the story when it is about one story:
  `nu-sdlc decision defer <US-id> "<question>" --option ... --option ...`. It is deferred on the
  epic when it is about the whole request: `nu-sdlc decision defer <EP-id> ...`. An open decision
  on the epic holds every story of the epic.

## Tier and security

Invoke `nu-architect` with the story ids and the answers, and say that this is the quick workflow.
For each story it writes the ticket's `outputs/nu-architect-output.json` (tier, `blast_radius`,
rationale, `ui_surface`, `surface`, `personal_data`), as at Stage 08, and tightens the tier from the table in
`nu-skill-architecture` when the reach asks for it:
`nu-sdlc tier <US-id> hard-gate --stage quick --by nu-architect`. It writes the story's
`Blast-Radius`, the same file paths or globs as `blast_radius`:
`nu-sdlc field <US-id> Blast-Radius "<path>, <glob>"`. `Blast-Radius` changes only through
`nu-sdlc field`; it lists source files and folders, and test files and release paths need no entry.
It invokes `nu-security-architect` for every quick story, as at Stage 09: each one is async-review or above
and no threat model covers it (AGENTS.md rule 3).

When the architect returns, record each security review it reports. `nu-security-architect` has no
Bash: it writes its findings file with the Write tool, and the main session records the review:
`nu-sdlc review request <US-id> --kind security --by nu-architect`, then
`nu-sdlc new review "<title>" --kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>`
(the full path of the ticket's `artifacts/quick/threat-model.md`). The findings file holds a
table `| Finding | Severity | Disposition |` (Severity critical, high, medium or low; Disposition
`open`, `fixed <commit>`, `mitigated <test>` or `accepted <DC-id>`), or the line `No findings.`, and
one `Checked:` line. The CLI sets the verdict: an open critical or high finding, or one accepted
without a decision a human resolved, fails it and blocks Ready and Done. Ready is refused without
that record. Also log its pass, as every agent's work is logged:
`nu-sdlc log quick nu-security-architect <US-id> ok`; in a repository whose `config.json` has no
`security_review_kind`, that line is the record.

For a story that touches personal data, the architect invokes `nu-compliance-reviewer` with the
story and applies a `tier_tighten_to` it returns with `nu-sdlc tier`. These reviews do not need
each other: the architect starts them in one message (each threat model goes to its own ticket
folder; the compliance review writes no file).

When the architect finds that a line of the fit check fails, do not make the stories Ready. Defer
on the epic, because the question is about the whole request: `nu-sdlc decision defer <EP-id> "Not quick: <the line>. Go on here, or move to the
full pipeline?" --option "go on" --option "full pipeline"`, log
`nu-sdlc log quick nu-prd-creator <EP-id> deferred --note "not quick: <the line>"`, and stop. A
human answers.

The verify floor checks this too. When a quick story changes a path that is never quick (a
migration or schema, infrastructure, a CI workflow, an API contract file), the floor fails with
`not quick: <paths>` and defers one decision on the story. A human answers it.

Otherwise `nu-sdlc transition <US-id> Ready` for each story.

If a command above is refused, or an agent cannot do its part:
`nu-sdlc route quick <EP-id> --note "<the agent or command, and what failed>"` and do what it
says.

`nu-sdlc log quick nu-prd-creator <EP-id> ok --note "<n> stories"`.

## Build, verify, release

Run `nu-sdlc plan --epic <EP-id>`. Continue as `/nu-sdlc run --parallel 3`
(`stages/run-parallel.md`) when one `parallel_groups` entry holds more than one Ready story (the
CLI puts stories in one group only when no `Depends-On` links them and their `Blast-Radius` lists
do not overlap), and the main checkout is on the base branch with no uncommitted changes to
tracked files (SKILL.md, "You are the orchestrator"). Otherwise continue as plain `run`. Either way `nu-sdlc next` returns
each Ready story at Stage 10. When the
ticket's `ui_surface` is true and `nu-sdlc history --artifact-id <US-id>` shows no `07-design` `ok`,
run Stage 07 first (`stages/07-design.md`); `nu-sdlc next` then resumes inside Stage 07 and goes on
to Stage 10. Read `stages/10-implementation.md`, `stages/11-verification.md` and
`stages/12-release.md` and follow each exactly, with these three notes:

- The story's criteria and `nu-sdlc interview show <EP-id>` stand in for
  `outputs/nu-prd-creator-output.json`, the BRD and the FRD. Say so when you invoke an agent that
  names one of them as an input.
- No documentation stub exists from Stage 06. At Stage 12 `nu-technical-writer` writes the page
  from the story and the shipped diff.
- When the ticket's `ui_surface` is true, Stage 07 ran and wrote the component spec. Invoke
  `nu-accessibility-engineer` at Stage 11 on the built UI all the same, as for any UI story.

Nothing else is relaxed for a quick story: the specialists of Stage 11 run when their triggers
fire, a hard-gate story waits for a human to run `nu-sdlc signoff`, and with `integration: pr` a
human runs `nu-sdlc pr open` and merges.

Stage 10's optional savvy-flow workers (`stages/10-implementation.md`) apply here with the same
rules: only `nu-developer` starts one, for implementation sub-tasks only; it reviews the diff, the
commit stays with the Stage 10 seats, and no one may delegate a review verdict to a savvy worker.
