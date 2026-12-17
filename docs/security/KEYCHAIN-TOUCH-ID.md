# Touch ID instead of typing the passphrase (macOS)

On a Mac, nu-sdlc can keep your authorization key in the login keychain. A human-only command then
asks for Touch ID, or the device password, instead of the typed passphrase. Everything else stays the
same: the command still refuses under Claude Code (`CLAUDECODE=1`) and still needs a terminal. The
ledger, its check values and `nu-sdlc human audit` do not change.

## Turn it on

1. You need `/usr/bin/swiftc`. If it is missing, run `xcode-select --install`.
2. In your own terminal (not in Claude Code), run this once and type the passphrase:

   ```sh
   nu-sdlc human keychain enable --name Fayaz
   ```

   nu-sdlc checks the passphrase against the store, then derives the key from it (the same PBKDF2
   output a typed passphrase gives). It stores **the key, never the passphrase**, in the login keychain
   as service `nu-sdlc-human`, account `Fayaz`. Your record in `~/.config/nu-sdlc/humans.json` gets a
   `keychain` marker: the key's check value of a fixed text, used to spot a wrong key. The first run
   builds a small helper into `~/.config/nu-sdlc/bin/nu-sdlc-keychain` (mode 700, signed ad hoc with
   the hardened runtime).
3. Your next human-only command, for example `nu-sdlc pause --by Fayaz`, shows a Touch ID prompt that
   reads `nu-sdlc: authorize pause repo as Fayaz`. Approve it only if you just ran that command
   yourself. `nu-sdlc human audit` shows `nu-sdlc: check the ledger as Fayaz`.

When the keychain cannot be used, nu-sdlc asks you to type the passphrase. That covers a cancelled or
failed Touch ID, a missing item, a helper it refuses to run, and a check bigger than the helper takes
(more than 1,000 check values in one run, or a scope longer than 400 characters). A cancelled or failed
Touch ID counts as one wrong passphrase toward the lockout (5 in a row pause your name for 10 minutes).
A key that does not match the marker is refused and also counts. This happens after you enroll again
with a new passphrase; run `enable` again to fix it.

## Turn it off

```sh
nu-sdlc human keychain disable --name Fayaz
```

This removes the keychain item and the marker. You type the passphrase again from then on.

## What the helper does, and never does

The helper keeps the key. It never prints or returns it, and it has no command that reads it out.
Its only commands are `store` (the key arrives on stdin, once), `delete`, and `mac`:

1. `mac` first reads one opening line naming at most one authorization to make: its action, scope and
   your name. **The helper words the Touch ID prompt itself, from those fields.** Any display text
   the caller sends is checked and never shown, so the prompt cannot say something other than what
   gets signed.
2. After Touch ID it answers the check value of the fixed marker text, which nu-sdlc compares with
   your store.
3. Then, in up to three batches (1,000 messages in all, 1 MiB per line, every field checked for exact
   shape), it answers:
   - the check value of the **one** authorization the prompt showed, once. Any other new
     authorization is refused.
   - `ok` or `bad` for an earlier check value it is given. These are the authorizations in your ledger
     and the last checkpoint, which `authorize` and `audit` check. It never makes those values; it only
     says whether they match.
   - the check value of a ledger checkpoint (what the ledger held when you last checked it).

nu-sdlc compares exactly as before: one HMAC-SHA256 per authorization over action, scope, name, nonce,
time and the ledger hash before it. By design, an authorization's check value holds only for that
exact action and scope (and that nonce, time and ledger prefix): change any of them and the check
fails.

## Which keychain, and what enforces your presence

The strongest option would be a keychain item with a `.userPresence` access control. With it, macOS
asks for Touch ID on every read, whichever program asks. That control exists only in the
data-protection keychain, and that keychain needs a `keychain-access-groups` entitlement. The
entitlement needs a provisioning profile, which an unsigned or ad-hoc signed command line tool cannot
have; such a tool gets `errSecMissingEntitlement` (-34018). The file-based login keychain does not
support `kSecAttrAccessControl` at all. So nu-sdlc uses this:

- **The item** is a plain generic password in the file-based login keychain. Its keychain ACL trusts
  only the helper binary that created it, identified by its code hash. Any other program that asks
  for it gets an **OS** dialog for your login keychain password. That includes `security
  find-generic-password -w`, a script, and a rebuilt or swapped helper.
- **Touch ID** is asked by the helper itself (`LAContext`, `.deviceOwnerAuthentication`) before it
  reads the item. That check lives in the helper's code, not in the item. The hardened runtime keeps
  other processes from changing that code while it runs: it ignores `DYLD_INSERT_LIBRARIES`, and with
  SIP on, a debugger cannot attach.
- **Python** refuses to run a helper or helper folder that is a symbolic link, is not owned by you,
  or is group- or world-writable. It rebuilds the helper when the Swift source's sha256 changes.

So presence is enforced by the helper's `LAContext` call, and the OS keychain ACL makes sure only that
helper can skip the OS dialog. The OS does not tie Touch ID to the item.

## What an agent running as you can and cannot do

- **Approving a prompt an agent started costs at most one authorization.** The agent can start the
  prompt itself: it can run `nu-sdlc` under a pseudo-terminal without `CLAUDECODE`, or run the helper
  directly. If you approve, it gets:
  - the check value of **one** authorization, for the action and scope the prompt showed you;
  - `ok` or `bad` for check values it already holds, which grants nothing new;
  - check values of ledger checkpoints, which grant nothing new either. Any process running as you
    can already delete the checkpoint, which turns that check off. Status lines that read the
    checkpoint already say the file is not proof.

  It never gets the key or the passphrase. It cannot make a second authorization, or one for another
  action or scope, without another prompt. **Deny every prompt you did not just cause**, and read the
  action and scope in it.
- It **cannot** read the key without you approving an OS prompt. Through the helper, that is the
  Touch ID prompt; through any other program, the keychain password dialog. The helper would not print
  the key even then.
- It **can** delete the item or clear the marker. You then type the passphrase. That costs you
  convenience, not safety.
- It **can** put a different key in the keychain. That key does not match the marker, so the command
  is refused and the attempt counts toward the lockout. If it also rewrites the marker, its check
  values fail `nu-sdlc human audit` with your typed passphrase.
- It **can** change the Swift source or the helper. The new binary is not in the item's ACL, so macOS
  shows the keychain password dialog. If you did not just update nu-sdlc, click Deny. After an update
  that changed the helper, that dialog is expected once; enter the password, or run `enable` again.
- The limits in `nu_sdlc/human.py`'s docstring still apply. Someone running as you can edit nu-sdlc's
  code before you run it, swap the store, or guess a weak passphrase offline from the store.
- **root** can do anything: read the keychain once it is unlocked, replace the helper, and read memory.

## Check it by hand

The tests (`nu_sdlc/tests/test_human_keychain.py`) build the real helper with `-D
NU_SDLC_TEST_KEYSTORE`. That build uses a folder instead of the keychain and an environment variable
instead of Touch ID; the production build never includes that code. A real Touch ID round trip is
manual, and its test is skipped:

1. `nu-sdlc human keychain enable --name Fayaz` (type the passphrase).
2. `nu-sdlc pause --by Fayaz`: a Touch ID prompt reading `nu-sdlc: authorize pause repo as Fayaz`.
   Approve it.
3. `nu-sdlc resume --by Fayaz`: cancel the prompt. The terminal says `type the passphrase instead`.
   Type it.
4. `security find-generic-password -s nu-sdlc-human -a Fayaz -w`: macOS asks for the keychain password
   instead of printing the item. Click Deny.
5. `nu-sdlc human audit --name Fayaz`: a prompt reading `nu-sdlc: check the ledger as Fayaz`, then
   PASS.
6. `nu-sdlc human keychain disable --name Fayaz`.
