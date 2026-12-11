# 10 — Final readiness assessment

Evidence references are to 01 (forensic review), 06 (attacks) and 07 (tests and CI).

**1. Is nu-sdlc suitable for supervised delivery?** Yes, with conditions. Every attack that a
well-behaved or mistaken agent would make through its tools is refused or detected (06: A1, A2, A4–A6,
A11–A22); the human decides every release, and the release record now checks the state it records
(A4). Conditions: a human enrolled right after install on each machine (RR3), `nu-sdlc human audit`
before relying on `RELEASED` (RR2; `status` now says when it has not happened), a 3.10+ `python3` on
PATH (RR7), and host protection on the shared branch (RR4).

**2. Is its delivery state trustworthy?** As evidence, not as proof. It is consistent with the
records and recomputed where it can be (Verify lines at `gate --release` and at `release record`).
A process running as the owner's user can write a consistent history (A3). `status` now says so in
its `trust:` lines instead of presenting the state as verified.

**3. Can a same-user agent forge `RELEASE_READY`?** Yes, by writing the ledger and files with a
script whose Verify lines truly pass (A3, `test_open_r3_*`). It cannot get the human to record a
release on a state whose Verify lines fail (A4).

**4. Can it forge `RELEASED`?** Yes, as far as the gate and `status` can tell (A7, A8; the prior
audit's "cannot" was wrong). With a human enrolled it is detected by `human audit` and refuses the
human's next human-only action, and `status` flags a release record outside the last keyed check.
With no human enrolled, an agent can enroll itself and record a `RELEASED` whose check values pass the audit; `status` shows a cue only when the agent skipped the human store (R-5c in 11). Enroll before any agent runs.

**5. Can it impersonate human authorization?** Not through the CLI: every human-only command needs
the passphrase at a terminal, and a typed name is never enough. By a script, it can write an
authorization the gate accepts but `human audit` rejects (A14), or, on a machine where no human has
enrolled, enroll itself with its own passphrase (A9).

**6. Does it have a genuine external release boundary?** No. Neither repository has branch protection
or rulesets; the private repository cannot have them on its current plan (01, 03). A proposal for the
public repository is ready (`github-ruleset-main.json`); nothing was applied.

**7. Is it suitable for unattended execution?** No. Unattended use needs Option B (state, CLI and
store under a user the agent is not) and Option C (protected branches with a required review), and a
current live-eval run; none exists.

**8. What remains before production approval?**
1. Owner decision on the threat model (03): supervised (recommended now) or protection against a
   compromised same-user agent.
2. Host protection: apply the ruleset to `nu-sdlc-public`; decide the private repository's plan.
3. Enroll a human on every machine that runs it; fix PATH so the hooks use 3.10+.
4. Commit this branch (the owner's review of the diff), let CI run on it.
5. Budget and run the smoke and full live tiers on the committed head (08).
6. For unattended or adversarial use: build Option B, starting from the design in 03 (running
   untrusted commands as the agent's user is the part that needs code).

Overall: the independently executable work is done and tested; the system is **not production-ready
for unattended or adversarial use**, and is **ready for supervised use** once items 2 and 3 are done.
