# nu-sdlc explained: a guide for people and teams

This guide explains what nu-sdlc is, how it is built, and how a piece of work travels from a one-line
request to a release. It is written for developers, tech leads, product owners and anyone joining a
team that uses it. The [README](../README.md) is the one-page start; [REFERENCE.md](REFERENCE.md) is the full reference. Start here.

---

## Contents

1. [What nu-sdlc is, in one minute](#1-what-nu-sdlc-is-in-one-minute)
2. [The five ideas behind it](#2-the-five-ideas-behind-it)
3. [The big picture](#3-the-big-picture)
4. [Architecture breakdown](#4-architecture-breakdown)
5. [The lifecycle: 7 phases, 14 stages](#5-the-lifecycle-7-phases-14-stages)
6. [Every stage in plain language](#6-every-stage-in-plain-language)
7. [Choosing a path: start, quick, hotfix and the others](#7-choosing-a-path-start-quick-hotfix-and-the-others)
8. [The life of a story](#8-the-life-of-a-story)
9. [How much human review: the three tiers](#9-how-much-human-review-the-three-tiers)
10. [Quality gates: how "done" is proven](#10-quality-gates-how-done-is-proven)
11. [Humans and agents: who may do what](#11-humans-and-agents-who-may-do-what)
12. [Working with different coding agents](#12-working-with-different-coding-agents)
13. [Security and trust, honestly](#13-security-and-trust-honestly)
14. [Getting started as a team](#14-getting-started-as-a-team)
15. [Day-to-day cheat sheet](#15-day-to-day-cheat-sheet)
16. [What a project looks like after adoption](#16-what-a-project-looks-like-after-adoption)
17. [FAQ and troubleshooting](#17-faq-and-troubleshooting)
18. [Glossary](#18-glossary)

---

## 1. What nu-sdlc is, in one minute

nu-sdlc is a **software delivery lifecycle that AI coding agents run, with humans in control of the
decisions that matter.**

You type one line, for example:

```
/nu-sdlc start "Let customers export their invoices as CSV"
```

A team of 42 specialised agents then:
- interviews you once;
- writes the requirements;
- designs the architecture;
- breaks the work into stories;
- implements each story on its own branch;
- tests and reviews it;
- releases it.

You are asked only for what an agent must not decide alone: answers about the business, judgment
calls, and sign-offs on risky changes.

Underneath sits a small command-line tool, `nu-sdlc` (Python 3.10+, no dependencies). It is the
**only** thing allowed to change the project's delivery state. Agents do the work; the CLI decides
whether the work counts.

---

## 2. The five ideas behind it

| Idea | What it means in practice |
|---|---|
| **Agents work, code decides.** | An agent can write code and documents, but it cannot mark a story *Done*, invent a story id or claim a test passed. Only the `nu-sdlc` CLI writes state, and it checks the evidence first. |
| **Evidence, not claims.** | "Tests pass" counts only if `nu-sdlc verify run` ran them on that commit and recorded the result. A hand-written "Verified: yes" fails the gate. |
| **Humans decide, once and in batches.** | You answer the interview at the start and resolve deferred decisions in batches. Agents never wait idle: they park a question and keep going. |
| **Depth adapts to the work.** | A one-line bug fix takes the short path; a new product area gets the full requirements, architecture and security review. Mandatory checks never become optional on the short path. |
| **Everything leaves a trail.** | Every state change is an event in an append-only, hash-chained ledger in the repository, so the history of a story can be audited later. |

---

## 3. The big picture

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    H["👤 Human<br/>asks, answers, approves"]:::human
    O["Orchestrator<br/>(your Claude Code session)"]:::agent
    A["42 specialist agents<br/>analyst · architect · developer<br/>QA · security · release · SRE"]:::agent
    C["nu-sdlc CLI<br/>the only writer of state"]:::core
    S[("Project state<br/>nu-sdlc/ folder<br/>epics · stories · reviews")]:::store
    L[("Ledger<br/>append-only, hash-chained")]:::store
    R[("Your code<br/>git repo and branches")]:::store

    H -->|"/nu-sdlc start ..."| O
    O -->|"delegates each stage"| A
    A -->|"writes code"| R
    A -->|"runs nu-sdlc commands"| C
    H -->|"human-only commands<br/>(Touch ID / passphrase)"| C
    C --> S
    C --> L
    C -->|"reads, checks"| R

    classDef human fill:#FAECE7,stroke:#993C1D,color:#712B13
    classDef agent fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef core fill:#E6EEF9,stroke:#2B5A9B,color:#173A6B
    classDef store fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
```

There are three kinds of participant:
- **The human**, usually the tech lead or product owner, starts work, answers questions and signs
  off.
- **The agents** do the work. Your Claude Code session acts as the orchestrator: it hands each stage
  to the right specialist and runs the CLI commands, but writes no code or documents itself.
- **The CLI** keeps the books. It refuses any state change whose evidence is missing.

---

## 4. Architecture breakdown

### 4.1 Layers

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TB
    subgraph L1["① Interface: how people and agents start work"]
        SK["/nu-sdlc skill<br/>(Claude Code)"]
        AM["AGENTS.md block<br/>(Codex, Hermes, Cursor…)"]
        CLI["nu-sdlc command line"]
    end
    subgraph L2["② Knowledge: who does what"]
        AG["42 agent definitions<br/>agents/nu-*.md"]
        REG["Stage registry<br/>14 stages · owners · gates"]
        SKL["Skills and architecture principles"]
    end
    subgraph L3["③ Control: the rules"]
        LOOP["Loop<br/>next · plan · route"]
        GATE["Gate and verify floor"]
        HUM["Human authorization<br/>Touch ID / passphrase"]
        HOOK["Guard hooks<br/>(Claude Code)"]
    end
    subgraph L4["④ State: the record"]
        ST["Epics, stories, reviews<br/>nu-sdlc/*.md"]
        LED["Ledger<br/>nu-sdlc/.ledger/events.jsonl"]
        CFG["Profile and policy<br/>nu-sdlc/config.json"]
    end
    L1 --> L2 --> L3 --> L4
```

### 4.2 Components

| Component | Where | Responsibility |
|---|---|---|
| **CLI** | `nu_sdlc/cli.py` | One entry point, `nu-sdlc <command>`, for humans and agents alike. |
| **Artifacts** | `nu_sdlc/artifacts.py`, `ids.py` | Epics, stories and reviews as Markdown files with ids the CLI mints. |
| **Status and gate** | `status.py`, `gate.py` | Allowed status transitions; the pre-commit gate that fails hand-written or inconsistent state. |
| **Verification floor** | `floor.py`, `verify.py` | Runs the project's own test, lint, type, build and security commands on the exact commit. |
| **Reviews** | `reviews.py`, `review_records.py` | Code and security reviews: who reviewed, the findings table, pass or fail. |
| **Loop** | `loop.py`, `graph.py`, `claims.py` | What to work on next, what may run in parallel, bounded retries, where a failure goes. |
| **Release** | `release.py`, `pr.py`, `deploy.py` | Release records, pull requests, post-deploy smoke checks, SBOM. |
| **Memory (ledger)** | `memory.py`, `locks.py` | The append-only, hash-chained event log and its locking. |
| **Human authorization** | `human.py`, `approvals.py`, `keychain.py` | Enrollment, Touch ID or passphrase prompts, sign-offs and approvals. |
| **Profile** | `profile.py` | Per-project commands (test, lint, sast…), branch rules, budgets, release settings. |
| **Adoption and install** | `adopt.py`, `install.py`, `hooks.py`, `projects.py` | Onboarding a repo; installing agents, skills, hooks and the AGENTS.md block. |
| **State service** | `service.py`, `service_client.py` | Optional: a separate OS identity that owns state, so agents reach it only through a socket. |
| **Agents and skills** | `agents/`, `skills/`, `architecture-principles/` | What each specialist knows and may do. Copied into each project by `nu-sdlc init`. |

### 4.3 Design constraints

- **Standard library only.** Nothing to install but Python 3.10+, so it runs on any developer
  machine and in CI.
- **State lives in the product repo,** under `nu-sdlc/`, versioned with the code. There is no
  external database.
- **Deterministic.** Ids, statuses and verdicts come from code, never from a model's opinion.

---

## 5. The lifecycle: 7 phases, 14 stages

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    subgraph P0["Phase 0 · Adoption"]
        S00["00 Adopt<br/>existing code only"]
    end
    subgraph P1["Phase 1 · Planning & Requirements (once per request)"]
        S01["01 Clarify<br/>interview"] --> S02["02 BRD"] --> S03["03 PRD"] --> S04["04 FRD"] --> S05["05 Architecture"] --> S06["06 Tickets"]
    end
    subgraph P2["Phase 2 · Design"]
        S07["07 Design<br/>UI stories only"]
    end
    subgraph P3["Phase 3 · Development"]
        S08["08 Dependencies"] --> S09["09 Planning"] --> S10["10 Implementation"]
    end
    subgraph P4["Phase 4 · Testing & Security"]
        S11["11 Verification"]
    end
    subgraph P5["Phase 5 · Release"]
        S12["12 Release"]
    end
    subgraph P6["Phase 6 · Operations"]
        S13["13 Observe<br/>on demand"]
    end
    S00 -.-> S01
    S06 --> S07 --> S08
    S10 --> S11 --> S12
    S12 -.-> S13
    S13 -.->|"a finding a human accepts<br/>becomes new work"| S01
```

There are two levels:
- **Per request (engagement):** Stages 00–06 run once for the whole request and produce the
  documents and the list of stories.
- **Per story (ticket):** Stages 07–12 run separately for every story, and several stories can be in
  flight at once.

Stage 13 runs when someone asks for it.

---

## 6. Every stage in plain language

| # | Stage | What happens, simply | Who does it | What it produces | It cannot finish until… |
|---|---|---|---|---|---|
| 00 | **Adopt** | For an existing codebase: take stock of the stack, tests, CI and work in flight, and write "as-is" documents. | architect, business analyst, technical writer | `baseline.json`, as-is docs | it has run once; never for a new project |
| 01 | **Clarify** | The agent interviews you: users, scope, data, security, quality, success, constraints, out of scope. One question at a time, 40 at most. | interviewer | recorded answers | you have confirmed the answers and the interview is closed |
| 02 | **BRD** | Business requirements: why we are doing this and what success means. | PRD creator, reviewed by the analyst | BRD | its required sections are present |
| 03 | **PRD** | Product requirements: the features. | PRD creator, reviewed by the analyst | PRD | every feature traces to a business objective |
| 04 | **FRD** | Functional requirements: exact behaviour. | PRD creator, analyst, tech lead | FRD | every requirement traces to a feature |
| 05 | **Architecture** | The design, and a **risk tier** for every story. Security and compliance reviewers join when needed. | architect (+ security architect, compliance reviewer) | architecture, tiers | every story has a tier |
| 06 | **Tickets** | Epics and stories with acceptance criteria and how each will be verified, plus estimates. | PRD creator, tech lead, product manager, estimator | stories in `nu-sdlc/` | the CLI's ticket check passes |
| 07 | **Design** | UX and UI design and an accessibility check, for stories with a user interface. | UX researcher, UI designer, accessibility engineer | designs | done, or skipped with a reason (no UI) |
| 08 | **Dependencies** | Which stories depend on which, and which files each may touch. | architect | dependency links | the story exists; declared paths are checked against the real diff at release |
| 09 | **Planning** | The implementation plan and its security review; the story moves to *Ready*. | architect (+ tech lead) | validated plan | a validated plan is recorded |
| 10 | **Implementation** | Code on the story's own branch, by the right specialist (backend, frontend, data, devops…). Bounded retries. | developer → a specialist engineer | commits | a validated plan exists; retries stay within limits |
| 11 | **Verification** | The verify floor (tests, lint, security scans), acceptance criteria, and an independent code review. | QA reviewer + specialists (code review always; security, performance, accessibility… as needed) | verify records, reviews | every acceptance criterion passes on the tested commit |
| 12 | **Release** | Release checks, a pull request or local merge, sign-off when the tier needs it. | release agent (+ release manager, writer, finops) | release record, merged code | the tier's conditions are met (hard-gate needs your sign-off) |
| 13 | **Observe** | Look at production: reliability, security, data, performance, cost. Findings wait for a human. | SRE, secops, data, performance, finops, incident commander | findings | (no gate) a human decides what becomes new work |

---

## 7. Choosing a path: start, quick, hotfix and the others

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TD
    Q{"What do you have?"}
    Q -->|"an existing codebase,<br/>first time"| AD["/nu-sdlc adopt"]
    Q -->|"just an idea,<br/>not sure it is worth it"| DI["/nu-sdlc discover &quot;idea&quot;<br/>2–3 sized options, you choose"]
    Q -->|"a production problem"| HF["/nu-sdlc hotfix &quot;problem&quot;<br/>≤4 triage questions, 1 story,<br/>straight to Stage 10"]
    Q -->|"a small, clear change"| QK["/nu-sdlc quick &quot;request&quot;<br/>≤4 questions, ≤3 stories"]
    Q -->|"a feature or project"| ST["/nu-sdlc start &quot;request&quot;"]
    ST -->|"fits the quick lane?"| FIT{"fit check"}
    FIT -->|"yes"| QK
    FIT -->|"no"| FULL["Full pipeline<br/>Stages 01–12"]
    Q -->|"big or uncertain;<br/>skip the fit check"| SF["/nu-sdlc start --full &quot;request&quot;"] --> FULL
    Q -->|"outdated or vulnerable<br/>dependencies"| MA["/nu-sdlc maintain"]
```

| Path | Skips | Never skips |
|---|---|---|
| **start** (full) | nothing | — |
| **quick** | 01–06, 08, 09 (07 still runs for UI) | tier at least `async-review`, so a code review and security review are always on record; the verify floor; the gate |
| **hotfix** | 01–07 (08, 09 optional) | tier at least `async-review`; the security architect reviews the fix; a root-cause story follows the release |

`start` runs the fit check itself and takes the quick lane only when every condition holds.

---

## 8. The life of a story

```mermaid
%%{init: {'theme': 'neutral'}}%%
stateDiagram-v2
    [*] --> Draft: nu-sdlc new story
    Draft --> Ready: every criterion has a Verify line<br/>+ security review when required
    Ready --> InProgress: branch started
    InProgress --> Verified: verify floor + acceptance criteria pass<br/>+ independent code review passes
    Verified --> Done: release checks pass,<br/>code merged, sign-off if hard-gate
    Verified --> InProgress: rework needed
    Draft --> Blocked
    Ready --> Blocked
    InProgress --> Blocked: retries used up,<br/>or waiting on a decision
    Verified --> Blocked
    Blocked --> Draft: unblocked
    Blocked --> Ready: unblocked
    Blocked --> InProgress: unblocked
    Blocked --> Verified: unblocked
    Draft --> Abandoned: human only
    Ready --> Abandoned: human only
    Blocked --> Abandoned: human only
    Done --> [*]
    state "In Progress" as InProgress
```

Every arrow is a `nu-sdlc transition` command, and the CLI checks its condition before writing it.
A status typed into the story file by hand fails the gate.

---

## 9. How much human review: the three tiers

The architect gives each story a tier at Stage 05. A tier can be **tightened later, never
loosened.**

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    A["autonomous<br/>ships when acceptance<br/>criteria pass"]:::low --> B["async-review<br/>+ an independent code review<br/>(reviewer ≠ author)"]:::mid --> C["hard-gate<br/>+ a human sign-off"]:::high
    classDef low fill:#E1F5EE,stroke:#0F6E56
    classDef mid fill:#FFF4D6,stroke:#9A6B00
    classDef high fill:#FAECE7,stroke:#993C1D
```

Anything that touches **authentication, payments, personal data or a shared contract** is never
`autonomous`. Quick and hotfix work is always at least `async-review`.

---

## 10. Quality gates: how "done" is proven

```mermaid
%%{init: {'theme': 'neutral'}}%%
sequenceDiagram
    autonumber
    participant Dev as Developer agent
    participant CLI as nu-sdlc CLI
    participant QA as QA / reviewers
    participant Rel as Release agent
    participant H as Human
    Dev->>CLI: branch start · transition In Progress
    Dev->>Dev: write code, commit
    QA->>CLI: verify floor (tests, lint, types, build, sast, deps on this commit)
    CLI-->>QA: pass / fail, recorded in the ledger
    QA->>CLI: verify run (every acceptance criterion)
    QA->>CLI: review request → new review (findings table)
    CLI-->>QA: verdict from the findings: an open critical/high finding fails it
    QA->>CLI: transition Verified
    Rel->>CLI: verify floor · gate --release · pr preview
    alt tier = hard-gate
        Rel-->>H: waiting for sign-off
        H->>CLI: nu-sdlc signoff (Touch ID / passphrase)
    end
    Rel->>CLI: merged → transition Done (refused unless the verified commit is in the base branch)
```

| Check | What it does | When |
|---|---|---|
| `nu-sdlc gate` | Fails hand-written ids, statuses or verified lines, broken links between records, a weakened policy, and unauthorized human-only records | before every commit |
| `nu-sdlc verify floor` | Runs the project's configured commands (`test`, `lint`, `typecheck`, `build`, plus `sast` and `deps` from tier async-review up) on the exact commit | Stage 11 and 12 |
| `nu-sdlc verify run` | Runs each acceptance criterion's `Verify:` command | Stage 11 |
| Reviews | Code review always; security, performance, accessibility and others as needed. The reviewer must not be the author | Stage 09 and 11 |
| Release gate | Declared files match the real diff, evals pass the configured rate, sign-off when needed | Stage 12 |

The commands come from the project's profile, so nu-sdlc works with any stack: Python, TypeScript,
Java, Go, Rust, .NET, Terraform and more. `nu-sdlc profile detect` proposes them from the repo's
manifests, and `nu-sdlc profile show` lists what is set.

---

## 11. Humans and agents: who may do what

| Only a human (asks for Touch ID or passphrase at a terminal) | Agents do autonomously |
|---|---|
| Enroll in a repository (`human enroll`) | Write requirements, designs and plans |
| Confirm the interview answers | Create epics and stories through the CLI |
| Resolve deferred decisions that need judgment | Implement code on story branches |
| Sign off hard-gate releases (`signoff`) | Run tests, scans, reviews and the verify floor |
| Mark a manual acceptance criterion (`verify mark`) | Fix defects within bounded retries |
| Change the profile and policy (`profile set`) | Prepare releases and pull requests |
| Approve governance (`readiness approve`) | Observe production and report findings |
| Abandon a story; open a pull request when `integration: pr` | Park questions as deferred decisions and keep working |

**The rule for agents:** never run a human-only command for you, never type your passphrase, and
never answer an authentication dialog. They defer the step and continue with other work.

```mermaid
%%{init: {'theme': 'neutral'}}%%
sequenceDiagram
    participant A as Agent
    participant CLI as nu-sdlc CLI
    participant W as attention wait (background)
    participant D as Desktop notification
    participant H as Human (own terminal)
    A->>CLI: decision defer US-12 "Which retention period?"
    A->>W: nu-sdlc attention wait --dialog
    W->>D: project · task · why you · exact command · consequence
    Note over A: keeps working on stories that do not depend on it
    D-->>H: popup (reminders 5 min → 1 h)
    H->>CLI: decision resolve … (Touch ID / passphrase)
    W->>CLI: answered after the wait began? enrolled human? cited? inside the keyed checkpoint? ledger clean?
    W-->>A: exit 0: verified → the dependent work resumes
    Note over W: 3 timeout · 4 declined · 5 not delivered · 6 unverified → it stays pending
```

**How you are told.** The moment an agent stops for you, it starts `nu-sdlc attention wait --dialog`.
You get a desktop notification and a dialog naming the project, the task, why it needs a person,
the exact command, what happens when you run it, and how to approve. The dialog cannot approve
anything: you approve in your own terminal, after reading the Touch ID or passphrase prompt. The
agent resumes only after the CLI has checked your authorization on record. `nu-sdlc attention list`
shows everything waiting for you at any time.

---

## 12. Working with different coding agents

All agents use the same `nu-sdlc` command and the same state. How each one learns the workflow, and
what holds it to the rules, differ:

| Agent | Learns the workflow from | Held by |
|---|---|---|
| **Claude Code** | `/nu-sdlc` skill, `.claude/agents`, hooks (`nu-sdlc init`) | guard hooks on its tool calls + the gate |
| **Codex, Hermes, Cursor, Copilot, terminal agents** | the managed block in `AGENTS.md` (`nu-sdlc init --agents-md`) | the gate (instructions are guidance only) |
| **Any agent running as a separate OS user** (`nu-agent`) with the state service | the same files | the operating system: it cannot write the state, the human store or the service code |

Being able to *use* nu-sdlc is not the same as being *held* by it. Only a separate OS identity is a
real boundary against a misbehaving agent; see
[security/AGENT-ENFORCEMENT.md](security/AGENT-ENFORCEMENT.md).

---

## 13. Security and trust, honestly

**What is protected today:**
- **Tamper-evident history.** Each ledger event carries the hash of the one before it, starting from
  a per-project id, so an edited or removed line in the middle breaks the chain.
- **Human-only actions.** They need Touch ID or the enrolled passphrase, and each one is recorded
  with a keyed check value that `nu-sdlc human audit` can verify.
- **No self-certification.** Reviewers cannot be the authors; verdicts come from findings tables;
  verified means "ran on this commit".
- **A safe profile.** Changing the commands that check the code is a human-only action, and a file
  edited behind the CLI's back fails the gate.

**Known limits, pinned by tests** (`nu_sdlc/tests/test_approval_integrity.py`):
- The gate does not verify approval signatures. A process running as the same OS user can forge an
  approval that counts until `nu-sdlc human audit` runs.
- The newest approval record can be cut without detection by anyone who lacks the human's key.
- An approval is not yet bound to one repository.

The fix plan, moving to public-key signed approvals verifiable from a fresh clone, is in
[security/APPROVAL-INTEGRITY.md](security/APPROVAL-INTEGRITY.md). Until it lands, run
`nu-sdlc human audit` before relying on an approval, and approve only from your own terminal after
reading the full dialog text.

---

## 14. Getting started as a team

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    I["1 · Install once<br/>per machine"] --> N["2 · nu-sdlc init<br/>in the project"] --> E["3 · human enroll<br/>(each approver)"] --> C["4 · commit<br/>nu-sdlc/ and .claude/"] --> R["5 · /nu-sdlc start …<br/>in Claude Code"]
```

**1. Install** (macOS or Linux; Python 3.10+ and git):

```bash
curl -fsSL https://raw.githubusercontent.com/Fayaz-Deen/nu-sdlc-public/main/install.sh | bash
exec $SHELL -l
```

**2–4. Set up a project** in your own terminal:

```bash
cd your-project
nu-sdlc init --product your-project --agents-md   # --agents-md if non-Claude agents work here
nu-sdlc adopt --product your-project              # existing code only
nu-sdlc human enroll --name <you>                 # Touch ID / passphrase
git add AGENTS.md .claude nu-sdlc && git commit -m "Adopt nu-sdlc"
nu-sdlc profile show                              # check the test/lint/security commands it found
```

**5. Start work** in Claude Code, opened in that folder:

```
/nu-sdlc start "Let customers export their invoices as CSV"
```

**Team roles that work well:**

| Role | Does |
|---|---|
| Product owner | answers the interview; resolves product decisions |
| Tech lead | enrolled approver; signs off hard-gate releases; owns the profile |
| Engineers | run `/nu-sdlc run`, review agent output and pull requests |
| Security | reviews tier and security findings; is consulted on hard-gate items |

---

## 15. Day-to-day cheat sheet

| I want to… | Command |
|---|---|
| See where everything stands | `nu-sdlc status` |
| See what happens next and why | `nu-sdlc next` · `nu-sdlc plan` |
| Start a feature | `/nu-sdlc start "…"` |
| Do a small change | `/nu-sdlc quick "…"` |
| Fix production | `/nu-sdlc hotfix "…"` |
| Continue all ready work | `/nu-sdlc run` or `/nu-sdlc run --parallel 3` |
| Work on one story | `/nu-sdlc ticket US-…` |
| Review a pull request | `/nu-sdlc review-pr <PR or branch>` |
| See everything waiting for me | `nu-sdlc attention list` |
| Get a popup until I act | `nu-sdlc attention wait --dialog` |
| Answer waiting decisions | `nu-sdlc decision list`, then `nu-sdlc decision resolve …` in your terminal |
| Sign off a hard-gate story | `nu-sdlc signoff US-…` |
| Pause or resume all agent work | `nu-sdlc pause` · `nu-sdlc resume` |
| See who owns a stage | `nu-sdlc routing 11-verification` |
| Check the ledger's human records | `nu-sdlc human audit` |
| Update nu-sdlc itself | `~/nu-sdlc/install.sh --update` |

---

## 16. What a project looks like after adoption

```
your-project/
├── AGENTS.md                 # your text + a managed nu-sdlc block (with --agents-md)
├── .claude/
│   ├── agents/nu-*.md        # the 42 specialists
│   ├── skills/nu-sdlc/       # the /nu-sdlc workflow
│   ├── architecture-principles/
│   └── settings.json         # guard hooks (your own hooks are kept)
├── nu-sdlc/
│   ├── config.json           # profile and policy (human-only changes)
│   ├── stage-registry.json   # stages, owners, gates
│   ├── epics/  stories/  reviews/
│   └── .ledger/events.jsonl  # append-only, hash-chained history
└── … your code …
```

The engagement documents (BRD, PRD, FRD, designs) go to `$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/`,
outside the repository (default `~/workspace`).

---

## 17. FAQ and troubleshooting

**`/nu-sdlc` does not appear in Claude Code.** The project has not been initialised (`nu-sdlc init`
installs the skill into `.claude/skills/`), or Claude Code was opened in another folder.

**An agent says it is waiting for me.** Run `nu-sdlc next`. It lists the decisions, sign-offs and
manual checks that need a human. Run them in your own terminal.

**The gate fails with "hand-written".** Something edited state without the CLI. Undo that edit and
make the change with the matching `nu-sdlc` command.

**`verify floor` refuses: "commit or remove these first".** The floor checks a commit, so commit
your changes (or stash them) and run it again.

**It is too heavy for a tiny change.** Use `/nu-sdlc quick`. `start` also picks the quick lane by
itself when the request fits.

**Does it only work for Python?** No. The profile holds the project's own commands; `profile detect`
knows Make, npm, pnpm, yarn, bun, Python, Go, Cargo, Maven, Gradle, .NET, Terraform, Flutter and
SwiftPM.

**Does it need GitHub Actions?** No. Every check runs locally through the CLI. CI is optional.

**How do I remove it from a project?** `nu-sdlc install --remove-agents-md` removes the AGENTS.md
block. The `nu-sdlc/` and `.claude/` folders are ordinary files you can delete; your code is never
touched.

---

## 18. Glossary

| Term | Meaning |
|---|---|
| **Engagement / epic** | One request (feature, project, fix) and everything produced for it. |
| **Story (US-…)** | One deliverable slice of an epic with acceptance criteria; moves through Stages 07–12. |
| **Acceptance criterion (AC)** | A condition the story must meet, with a `Verify:` line saying how it is checked. |
| **Tier** | How much human review a story needs: autonomous, async-review or hard-gate. |
| **Verify floor** | The project's own test, lint, build and security commands, run on the exact commit. |
| **Gate** | The pre-commit check that fails hand-written or unauthorized state. |
| **Ledger** | The append-only, hash-chained history of every state change, in the repo. |
| **Deferred decision** | A question parked for a human so agents can keep working. |
| **Human-only command** | A command that asks the enrolled human for Touch ID or a passphrase. |
| **Profile** | The project's commands and rules in `nu-sdlc/config.json`. |
| **Orchestrator** | The main Claude Code session: delegates stages, runs the CLI, writes nothing itself. |
| **Seat** | A role a reviewer sits in (architect, security…), used to keep authors and reviewers apart. |
