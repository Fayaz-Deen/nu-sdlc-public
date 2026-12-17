# Human attention: notifications that never approve

`nu_sdlc/attention.py` tells the human when the workflow needs them and lets a workflow resume only
after their authorization is on record and checks out. It is a **communication** mechanism. The
authorization mechanism is unchanged: the human-only commands, `human.authorize`, Touch ID or the
enrolled passphrase at a terminal.

## What it does

| Step | How |
|---|---|
| 1. Pause the dependent work | The agent stops the work that needs the human (`next` exit 3, a deferred decision, a refused human-only command) and keeps working on what does not. |
| 2. Find what waits | `attention.pending(root)`, derived from state on every call: the reasons `next` and `plan` give (`loop._rows`, `human: true`), one entry per open decision, an unsigned Verified hard-gate story, an unmerged Done story, `RELEASE_READY` (a release to record), nobody enrolled, and requests agents raised with `attention request`. |
| 3. Notify | macOS: `osascript display notification` (banner with sound) and, with `--dialog`, a modal dialog in its own process. Linux: `notify-send -u critical`. Any program: `NU_SDLC_ATTENTION=command` + `NU_SDLC_ATTENTION_CMD=<path>` gets the request as JSON on stdin (a chat webhook, a pager). Fallback: the terminal, with a bell. |
| 4. Say everything needed | Project (product and path), task (story or repo), why a human is needed, the exact command, the consequence, how to approve, the request id, and "this window approves nothing". |
| 5. Wait and remind | Poll every 5 s; remind after 5 min, doubling to 1 h; give up after 24 h by default (`--timeout`). |
| 6. Verify | `attention.verify`: no longer pending, and an authorization of the expected action (and scope) written **after the wait began**, by an enrolled human, cited by its effect record (`human.cited_problem`), inside the keyed checkpoint that human's authorization saved (`human.keyed_checked`), with no human-record problem (`human.problems`, the gate's check) and an intact hash chain. |
| 7. Resume or not | Exit 0 only when every request verified. Otherwise the request stays pending and the dependent work does not resume. |

Exit codes of `nu-sdlc attention wait`:

| Code | Meaning | The request |
|---|---|---|
| 0 | every request answered and verified | resolved |
| 3 | timed out | still pending |
| 4 | the human clicked Decline | still pending |
| 5 | timed out, and no notification was ever delivered | still pending; the failure was reported on every attempt (`notify-failed`) |
| 6 | the request stopped being pending without a verified human authorization | treat as an incident: `nu-sdlc gate`, then `nu-sdlc human audit` |

## The approval centre (popup)

| Button | What happens | What is recorded |
|---|---|---|
| **Approve & Execute** | For a decision: a second window lists each option with its consequence; pick one. `issue` makes a single-use token (random 128 bit, file 0600 in a 0700 folder) bound to the request id, the project path, the exact argument list and a fingerprint of everything shown; an `.inflight` lock refuses a second token while one runs. A Terminal window opens and runs `nu-sdlc attention execute <token>`. | Nothing by the click. `execute` writes only what the human-only command writes after Touch ID / the passphrase. |
| **Remind Me Later** | The popup closes; reminders continue on the backoff schedule. Closing the window or letting it time out counts the same. | Nothing. |
| **Decline** | The waiter exits 4 and announces it. | `declined id=… fp=…` under the reserved name (stage `attention`, outcome `deferred`). No authorization. The state the request waits on is unchanged, so the dependent work stays blocked; waiters skip a declined request until it changes. |

`attention execute <token>`, in the human's terminal, before anything runs:
1. renames the token file atomically (a second click or a replay finds it gone: refused);
2. refuses a token older than 15 minutes (stale), one issued for another project, and a request that is
   no longer pending;
3. recomputes the fingerprint and the argument list from the current request and refuses on any
   difference (the operation changed between the popup and the execution);
4. shows the project, task, operation and consequence, then runs the command in-process; the command
   asks for Touch ID or the passphrase like any human-only command;
5. verifies the result exactly as the waiter does and shows "Approved and verified" or "Not approved"
   (cancelled authentication leaves the request pending and allows a new click).

Without a GUI (`NU_SDLC_ATTENTION=stderr`, SSH, no zenity): `nu-sdlc attention centre` in the human's
terminal lists every request and offers the same three actions through the same `issue`/`execute`
checks. It refuses to start without a terminal, so an agent cannot drive it. Linux: the popup is a
`zenity` question dialog when zenity is installed, the execution window the first of
`x-terminal-emulator`, `gnome-terminal`, `konsole`, `xterm` (tested here with fakes only).

## What it can never do

- Write, simulate or reuse an authorization. Nothing in `attention.py` calls `human.authorize` or
  writes a human-stage record (pinned by `test_notifying_and_waiting_never_write_a_human_record`).
- Approve on a click. Approve & Execute only opens the window where the human authenticates
  (`test_a_click_on_approve_without_the_authorization_never_resumes`); Decline records a rejection,
  never an authorization (`test_declining_records_a_rejection_never_an_approval_and_keeps_the_work_blocked`).
- Run a token twice, late, elsewhere or for a changed request
  (`test_execute_runs_the_command_once_and_verifies_the_humans_authorization`,
  `test_a_double_click_gets_no_second_token`,
  `test_a_stale_changed_other_project_or_answered_request_is_refused_before_anything_runs`).
- Pass an option to a shell: values stay single arguments in the token, never in the script
  (`test_the_terminal_runs_a_single_use_token_never_the_values_in_a_shell`).
- Count an approval from before the wait (`test_an_approval_from_before_the_wait_is_not_reused`).
- Count a hand-edited "resolved" (`test_a_forged_answer_without_a_human_authorization_does_not_resume_the_workflow`).
- Count a script-appended auth+effect pair in the human's name. Such a pair passes every keyless
  gate check (V1 in `APPROVAL-INTEGRITY.md`); it lies outside the keyed checkpoint the human's own
  authorization saved, and the waiter refuses it
  (`test_an_authorization_appended_outside_the_keyed_checkpoint_does_not_resume`; with the checkpoint
  check disabled the test fails, which shows the check is what stops it).
- Count an agent's answer to a decision (`decision decide` with a basis) as a human's.

## Agent requests

`nu-sdlc attention request "<human-only command>" --why "<reason>" [--subject <id>] [--scope <s>]`
records a request under the reserved agent name `nu-sdlc` (so `nu-sdlc log` cannot write or withdraw
one) for a human-only command the state does not show by itself (a `profile set`, `human audit`,
`install --user`). It refuses any command that is not in `human.HUMAN_ONLY`. A request is answered
only by a verified authorization of the matching action. `attention withdraw <id>` removes one; it
grants nothing.

## Threats and limits

| Threat | Status |
|---|---|
| An agent shows a fake dialog asking for the passphrase | Out of this module's reach. The real prompt is Touch ID (a system sheet) or a passphrase at the human's own terminal, never a dialog. Every notification says "This window only tells you; it approves nothing". Never type a passphrase into a dialog or a chat. |
| An agent suppresses notifications (`NU_SDLC_ATTENTION=off`, killing the waiter) | Possible for a same-user agent. The human can always run `nu-sdlc attention list`; `nu-sdlc status` and `nu-sdlc next` still report WAITING_FOR_HUMAN. |
| An agent forges a pending request | Causes a needless notification only; a request grants nothing. |
| An agent reads a token file and runs `attention execute` itself | The token only leads to the human-only command, which refuses without the human's terminal (and inside Claude Code) and asks for Touch ID or the passphrase. |
| A same-user process appends a forged `declined` record | It suppresses reminders for that request only; it approves nothing, and `attention list`, `status` and `next` still show the work waiting. |
| A same-user process forges an authorization **and** rewrites the human store's checkpoint | Passes `verify` (V1 residual). Only `nu-sdlc human audit` (the human's passphrase recomputes every keyed check value) or public-key signed approvals (planned) close it. |
| The waiter runs on another machine (CI, a teammate) | The keyed checkpoint is in the approving human's store, on their machine: run the waiter where the human approves. Elsewhere it reports the request unverified (fail-safe). |
| macOS Focus / Do Not Disturb hides banners | `osascript` still exits 0, so delivery is "submitted", not "seen". The dialog (`--dialog`) is modal and stays until answered or given up; reminders repeat. |

## Hermes and other environments

- Claude Code: the workflow skill starts the waiter with `run_in_background`.
- Hermes: run it with `terminal(background=true, notify=true)`; Hermes posts to the chat when it
  exits (0 verified, or the stop reason), in addition to the desktop notification.
- Codex, Cursor and other agents: the managed `AGENTS.md` block tells them to start it.
- Headless Linux / CI: `NU_SDLC_ATTENTION=command` with a script that posts to your chat or pager.
