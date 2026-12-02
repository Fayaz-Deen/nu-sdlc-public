# Stage 12 — Release

`nu-sdlc log 12-release nu-release-agent <US-id> started`.

If the story is hard-gate and its sign-off review already exists, this is the resumed run:
`nu-release-agent` invokes `nu-release-manager` only, then the gate below, then
`nu-sdlc transition <US-id> Done` and `nu-sdlc log 12-release nu-release-agent <US-id> ok --note "shipped hard-gate"`.

Otherwise `nu-release-agent` invokes `nu-technical-writer` (fills the Stage 06 documentation
stub from the shipped diff) and, unless the story is hard-gate, `nu-release-manager` (version
bump and changelog entry), in one message. Stage 12 changes documentation and the changelog only:
pipeline, infrastructure and instrumentation changes were made at Stage 10 and verified at
Stage 11.

Then the gate for this story: **`nu-sdlc gate --release --story <US-id>`**. It runs every invariant,
re-executes this story's `Verify:` lines and checks its tier's sign-off requirement. (Plain
`nu-sdlc gate --release` is repo-wide — every hard-gate story must be signed — and is the human's
command for tagging a product release, not a per-story step.)

- **FAIL on a hard-gate story whose only violation is the missing sign-off review** (the line ends
  "cannot release") — this is the hold, not a failure. Do not route and do not transition this story.
  Report that a human must run `nu-sdlc signoff <US-id> --by <name>`.
  `nu-sdlc log 12-release nu-release-agent <US-id> deferred --note "awaiting operator sign-off"`,
  then go back to `nu-sdlc next`: the loop goes on with other stories, and `nu-sdlc next` holds this
  one until the sign-off review exists, then hands it out again at Stage 12 (the resumed run above).
- **Any other FAIL** — `nu-sdlc route 12-release <US-id> --note "<violations>"`.

On PASS, by tier — every path is logged, nothing ships silently:

- **autonomous** — `nu-sdlc transition <US-id> Done`. `nu-sdlc log 12-release nu-release-agent <US-id> ok --note "shipped autonomous"`.
- **async-review** — the Stage 11 review is the review; `nu-sdlc transition <US-id> Done`, same log with `--note "shipped async-review"`.
- **hard-gate** — passes only on the resumed run, once the sign-off review exists: `nu-sdlc transition <US-id> Done`
  and `nu-sdlc log 12-release nu-release-agent <US-id> ok --note "shipped hard-gate"`.

After Done, Stage 13 runs on demand (`observe`).
