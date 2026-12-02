# Stage 12 — Release

`faylo log 12-release faylo-release-agent <US-id> started`.

If the story is hard-gate and its sign-off review already exists, this is the resumed run:
`faylo-release-agent` invokes `faylo-release-manager` only, then the gate below, then
`faylo transition <US-id> Done` and `faylo log 12-release faylo-release-agent <US-id> ok --note "shipped hard-gate"`.

Otherwise `faylo-release-agent` invokes `faylo-technical-writer` (fills the Stage 06 documentation
stub from the shipped diff) and, unless the story is hard-gate, `faylo-release-manager` (version
bump and changelog entry), in one message. Stage 12 changes documentation and the changelog only:
pipeline, infrastructure and instrumentation changes were made at Stage 10 and verified at
Stage 11.

Then the gate for this story: **`faylo gate --release --story <US-id>`**. It runs every invariant,
re-executes this story's `Verify:` lines and checks its tier's sign-off requirement. (Plain
`faylo gate --release` is repo-wide — every hard-gate story must be signed — and is the human's
command for tagging a product release, not a per-story step.)

- **FAIL on a hard-gate story whose only violation is the missing sign-off review** (the line ends
  "cannot release") — this is the hold, not a failure. Do not route and do not transition this story.
  Report that a human must run `faylo signoff <US-id> --by <name>`.
  `faylo log 12-release faylo-release-agent <US-id> deferred --note "awaiting operator sign-off"`,
  then go back to `faylo next`: the loop goes on with other stories, and `faylo next` holds this
  one until the sign-off review exists, then hands it out again at Stage 12 (the resumed run above).
- **Any other FAIL** — `faylo route 12-release <US-id> --note "<violations>"`.

On PASS, by tier — every path is logged, nothing ships silently:

- **autonomous** — `faylo transition <US-id> Done`. `faylo log 12-release faylo-release-agent <US-id> ok --note "shipped autonomous"`.
- **async-review** — the Stage 11 review is the review; `faylo transition <US-id> Done`, same log with `--note "shipped async-review"`.
- **hard-gate** — passes only on the resumed run, once the sign-off review exists: `faylo transition <US-id> Done`
  and `faylo log 12-release faylo-release-agent <US-id> ok --note "shipped hard-gate"`.

After Done, Stage 13 runs on demand (`observe`).
