---
name: nu-skill-semver-changelog
description: How to pick the version bump (Semantic Versioning 2.0.0) and write the changelog entry (Keep a Changelog 1.1.0) for a release. Used at Stage 12.
---

# nu-skill-semver-changelog

## Applies to
Auto-loads for `nu-release-manager`. Use it whenever a ticket's change is prepared for release.

## Method
1. Read the `breaking` field of the developer output and the diff.
2. Pick the bump by Semantic Versioning 2.0.0, version MAJOR.MINOR.PATCH:
   - MAJOR: an incompatible change to the public interface. `breaking: true` means MAJOR.
   - MINOR: new behaviour that stays compatible.
   - PATCH: a compatible bug fix.
   - Below 1.0.0 (0.y.z) anything may change; the project's own rule for 0.y.z bumps applies.
3. A bump resets the lower numbers to 0 (1.4.2 to 2.0.0, 1.4.2 to 1.5.0). `version_bump` is the kind of bump, never a version number. A repo with no version on record still gets a kind. Which number a release carries is set when a human tags the product release: that is no open question of the story, so no decision is deferred for it.
4. Write the entry by Keep a Changelog 1.1.0: under `## [Unreleased]`, in one of the sections Added, Changed, Deprecated, Removed, Fixed, Security.
5. One line per change a user can see, with the story id, saying what changed for the user.
6. For a hard-gate story, check that its sign-off review exists before writing the entry: run `python3 -m nu_sdlc status` for the review count, and look in the `reviews/` folder under the product's `nu-sdlc/` state root for a review of that story.

## Checklist
- [ ] The bump matches `breaking`.
- [ ] The entry is under Unreleased, in one of the six sections.
- [ ] Each line says what changed for the user, not how it was built.
- [ ] Each line has its story id.
- [ ] A hard-gate story has its sign-off review on record.

## Output
The entry in `CHANGELOG.md`:

```
## [Unreleased]
### Added
- Customers can save a cart and return to it later (STORY-42).
```

And in the reply to `nu-release-agent`: `version_bump` (major, minor, patch or none) and `changelog_entry` (the lines above). `nu-release-agent` records them in `outputs/nu-release-agent-output.json`.

## Do not
- Do not write an entry for a hard-gate story before its sign-off review exists.
- Do not bump for a change with no user-visible effect (a refactor, a test, a build change).
- Do not paste commit messages as the changelog.
- Do not invent a section outside the six.
- Do not write a version heading (`## [0.1.0]`) or a version file. The entry stays under Unreleased.
- Do not pick MINOR or PATCH when `breaking` is true.
