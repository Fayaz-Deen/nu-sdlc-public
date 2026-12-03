# Maintain — dependency upgrades as ordinary stories

`/nu-sdlc maintain` turns outdated and vulnerable dependencies into stories. It upgrades nothing
itself: the `run` loop does the work, with the same tiers and checks as any other story.

`nu-sdlc new epic "Maintenance: dependency upgrades <date>"` and use the id it prints as `<EP-id>`.
`nu-sdlc log maintain nu-dependency-engineer <EP-id> started`.

Invoke `nu-dependency-engineer`. It lists the dependencies with the project's own package manager
(its outdated and its audit command), and writes `artifacts/maintain/dependency-report.md`: for
each one the current version, the target version, whether the step crosses a major version, and
any known vulnerability with its identifier. It installs nothing and changes no lock file. With no
package manager or no audit command it returns `blocked: no dependency source`; nothing is reported
up to date without data.

It then puts the upgrades into groups that can ship and be rolled back alone: a vulnerable
dependency first, a major-version step in a group of its own, packages that must move together in
one group.

Read the project's test command: `nu-sdlc profile show` (`commands.test`). With no test command,
no story is opened: `nu-sdlc decision defer <EP-id> "no test command in the profile: how are upgrades verified?" --option "set commands.test" --option drop`,
log `deferred` and stop. A human runs `nu-sdlc profile set`.

Invoke `nu-architect` with the groups, in one message, for a tier per group. Then open one story
per group:

```
nu-sdlc new story "Upgrade <group>" --epic <EP-id> --tier <tier from nu-architect> \
    --body "<packages, from version, to version, vulnerability ids>" \
    --ac "When the upgrade is applied, the project's tests shall pass" --verify "shell <commands.test>" \
    [--field Depends-On=<US-id>,<US-id>]
```

Every story carries that `Verify` line; add an `--ac` and `--verify` pair for a vulnerability when
the audit command can prove it is gone. Put `Depends-On` on a group that needs another group first.

If `nu-sdlc new story` is refused, or the report cannot be written:
`nu-sdlc route maintain <EP-id> --note "<error text>"`.

`nu-sdlc log maintain nu-dependency-engineer <EP-id> ok --note "<n> stories"`. With no upgrade to
make, the note is `0 stories` and you stop. Otherwise continue into `run` (`nu-sdlc next` picks the
first story); each story enters at Stage 08.
