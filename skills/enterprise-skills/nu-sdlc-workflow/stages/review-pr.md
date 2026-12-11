# review-pr — review one pull request outside the pipeline

`/nu-sdlc review-pr <PR number | branch>` reviews a change that did not come through the pipeline: a
colleague's pull request, or a branch before it is opened. It is a read. It opens no story, logs no
stage, records no review in `nu-sdlc/`, and posts nothing to the git host.

1. Get the diff into a file under the session's temporary folder: for a pull request number,
   `gh pr diff <n>` and `gh pr view <n> --json title,body,baseRefName,files`; for a branch,
   `git diff <base>...<branch>` with the base from `nu-sdlc profile show`. On a failure (no `gh`, no access,
   no such branch), stop and tell the human what failed.
2. Invoke `nu-code-reviewer` in review-pr mode with: the diff file's path, the title and description,
   the list of changed files, and `docs/review-rules.md` when it exists. There is no story and no
   `blast_radius`: it skips the checks that need them and says which.
3. It returns the findings table (`| Finding | Severity | Disposition |`, every disposition `open`)
   and the `Checked:` line. Show them to the human as they are.

Posting the findings on the pull request is the human's choice and the human's action: give them the
table to paste, or the command `gh pr review <n> --comment --body-file <file>` to run themselves.
