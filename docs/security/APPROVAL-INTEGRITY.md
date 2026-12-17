# Approval integrity: guarantees, known defects and regression tests

How a human-only action (an approval, a sign-off, a decision) is authorized and recorded, what that
protects against today, and what it does not. The regressions that pin this down are in
`nu_sdlc/tests/test_approval_integrity.py`. Run them alone with:

```
python3 -m pytest -q -rxX nu_sdlc/tests/test_approval_integrity.py
```

## How it works today

1. `human.authorize` asks the enrolled human for the passphrase at a terminal, or for Touch ID through
   the keychain helper.
2. It audits every earlier authorization by that human (writing an `auth-check` line), then appends
   `auth <action> scope=<scope> by=<name> nonce=<n> prefix=<sha256 of the ledger so far> mac=<HMAC>`.
3. It saves a keyed checkpoint (ledger length, sha256 and an HMAC) in the human store,
   `~/.config/nu-sdlc/humans.json`, which is outside the repository.
4. The caller then appends the effect record. For example, `approvals.approve` writes
   `readiness approve governance=<digest> auth=<nonce>`.
5. The gate (`human.problems`, `approvals.governance_standing`) checks without any secret that:
   - the effect cites an authorization with the same action and scope;
   - that authorization is by an enrolled human;
   - it is cited by no other effect;
   - it is at most 10 minutes older than the effect.
6. `nu-sdlc human audit` recomputes every MAC with the human's key.

## What holds (green regressions)

| Test | Property |
|---|---|
| T3 | An effect rewritten to another digest is refused: it no longer matches its authorization's scope. |
| T5 | An authorization cannot be cited twice, so replaying an older approval's records is refused. |
| T7 | Restoring an older ledger below the stored checkpoint is detected without the key (`checkpoint_relation`). |
| T8b | The keyed audit detects a rewrite of the ledger and of the stored checkpoint (the checkpoint's MAC goes stale). |

## Known defects (strict xfail regressions; they must not be deleted or loosened)

| Id | Defect | Tests | Consequence |
|---|---|---|---|
| V1 | The gate verifies no MAC. | T4, T10 | Any process running as the same OS user, such as an agent, can append a well-formed authorization plus effect that the gate accepts until a human runs `human audit`. |
| V2 | The effect record is written **after** the keyed checkpoint. | T1, T2, T9 | Cutting the newest effect line is silent without the key, and can bring back an older approval (downgrade). |
| V3 | Without the key, a rewrite of the whole chain plus the stored checkpoint's length and sha256 is undetectable. | T8a | Only the keyed audit (T8b) sees it. |
| V4 | An authorization is not bound to its repository's `ledger_id`. | T6 | Its records can be copied into another project's ledger and count there. |

## Additional limits

- The keychain dialog policy accepts the macOS login password as well as Touch ID.
- `authorize` requires *a* controlling terminal; any process can open a pty. The `CLAUDECODE` refusal
  is a cooperative environment variable, not a control.
- The CLI, the hooks and the keychain helper's source run from the editable checkout, which the owner
  account (and so every agent running as the owner) can write.

**Consequence:** today an approval proves "the gate's bookkeeping is consistent". It does not prove "a
human authorized this" against an agent running under the same OS account. Run `nu-sdlc human audit`
before relying on any approval.

## Fix plan

Each step lands with the matching strict-xfail mark removed in the same change.

1. **Effect inside the transaction (V2).** `authorize` takes the effect line and writes `auth` +
   effect, then the checkpoint, under one ledger lock. T1, T2 and T9 go green.
2. **Ledger binding (V4).** The MAC message includes the repository's `ledger_id`. T6 goes green.
   Older authorizations stay verifiable under the old message format.
3. **Signed approvals (V1, V3).** A public-key signature that the gate verifies without any secret:
   - `ssh-keygen -Y sign` with an `ed25519-sk` key, a FIDO2 security key with PIN and touch, held by a
     separate macOS approver account;
   - `ssh-keygen -Y verify` against a committed `allowed_signers` with validity windows;
   - signed revocation statements;
   - expiry;
   - a sequence number plus a previous-statement hash, against downgrade.

   T4, T8a and T10 go green. This needs the owner's hardware key and approver account; see
   `docs/security/AGENT-ENFORCEMENT.md`.
