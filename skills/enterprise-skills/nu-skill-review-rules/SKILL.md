---
name: nu-skill-review-rules
description: Turn the review comments of a repository's merged pull requests into a short list of the team's own review rules, each with its evidence. Used by the learn-reviews workflow; the rules are then read by every code review.
---

# nu-skill-review-rules

## Applies to
Auto-loads for `nu-tech-lead` (writes the rules in the learn-reviews workflow) and `nu-code-reviewer` (checks a diff against them at Stage 11 and in review-pr).

## Method
Writing the rules (`nu-tech-lead`):
1. Read the comments file the main session collected: one line per review comment, with the pull
   request number, the reviewer, the file and the text. Skip bot comments, approvals with no text,
   and replies that only agree.
2. Group comments that ask for the same change, even in different words.
3. Keep a group as a rule only when it appears in at least 2 pull requests, or from at least 2 reviewers.
   One comment is a preference, not a rule.
4. Write each rule as one testable sentence a reviewer can check against a diff: "must", "never", a
   name, a pattern. Not "be careful with".
5. Drop a rule a tool already enforces (the repo's linter, formatter or type checker, `nu-sdlc profile show`)
   and a rule that contradicts a file under `architecture-principles/` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`) (name the conflict in `handoff`).
6. Write `docs/review-rules.md` in the product repo. Keep the rules a human removed in an earlier version
   out: a rule under `## Removed` stays removed.

Using the rules (`nu-code-reviewer`):
1. When `docs/review-rules.md` exists, check the diff against each rule after the checks of `nu-skill-code-review`.
2. A broken rule is a finding at severity `low` or `medium`, never higher, citing the rule id. A rule never overrides a principle.

## Checklist
- [ ] Every rule has at least 2 pull requests or 2 reviewers as evidence.
- [ ] Every rule is one testable sentence.
- [ ] No rule repeats what a configured tool checks.
- [ ] No rule contradicts an architecture principle.
- [ ] Rules under `## Removed` are not added back.

## Output
`docs/review-rules.md`:

```
# Review rules

Mined from <n> merged pull requests, <date>. A human reviews this file before it is committed.

| Id | Rule | Evidence |
|---|---|---|
| RR-1 | A new endpoint must have a test for the 401 response. | #41, #57, #63 |

## Removed
| Id | Rule | Why |
|---|---|---|
```

## Do not
- Do not copy a reviewer's comment as a rule; state the change it asks for.
- Do not name the people who wrote comments in a rule.
- Do not invent a rule the comments do not show.
