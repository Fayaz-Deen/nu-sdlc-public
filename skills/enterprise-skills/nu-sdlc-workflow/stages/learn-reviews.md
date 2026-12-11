# learn-reviews — the team's review rules from its own pull requests

`/nu-sdlc learn-reviews [--limit N]` reads the review comments of the last N merged pull requests
(default 30) and writes `docs/review-rules.md` in the product repo: the changes reviewers asked for
more than once, as rules every later code review checks (`nu-skill-review-rules`). It opens no story
and logs no stage.

1. Collect the comments into one file under the session's temporary folder, one line per comment:
   `#<pr> | <reviewer> | <file or -> | <text>`. Use `gh pr list --state merged --limit N --json number`,
   then for each number `gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate` (line comments) and
   `gh api repos/{owner}/{repo}/pulls/<n>/reviews --paginate` (review bodies). Without `gh` or access:
   stop and tell the human.
2. Invoke `nu-tech-lead` in learn-reviews mode with the comments file's path, the existing
   `docs/review-rules.md` when there is one, and the profile's commands (`nu-sdlc profile show`).
3. It writes `docs/review-rules.md` and returns the rule count and the groups it dropped, with why.
4. Tell the human: the file is a draft until they read it. They delete a wrong rule (or move it under
   `## Removed` so it is not mined again) and commit the file. Until it is committed on the base
   branch, a code review on another branch does not see it.

Rerun it every few weeks; a rule that stops appearing in comments stays until a human removes it.
