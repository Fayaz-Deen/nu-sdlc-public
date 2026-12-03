---
name: nu-skill-dependency-upgrade
description: How to list outdated and vulnerable dependencies, group them into upgrade stories, and make one upgrade safely. Used in the maintenance workflow and at Stage 10.
---

# nu-skill-dependency-upgrade

## Applies to
Auto-loads for `nu-dependency-engineer`. Use it whenever dependencies are listed for upgrade or an upgrade story is implemented.

## Method
Listing:
1. Find each ecosystem by its manifest and lockfile (`package.json` and its lockfile, `pyproject.toml` or `requirements.txt`, `go.mod`, `Cargo.toml`, `pom.xml` or `build.gradle`).
2. List outdated packages with the package manager's own command: `npm outdated`, `pip list --outdated`, `go list -m -u all`, `cargo outdated`, `mvn versions:display-dependency-updates`.
3. List known vulnerabilities with the ecosystem's audit tool: `npm audit`, `pip-audit`, `govulncheck ./...`, `cargo audit`, or OSV-Scanner for several ecosystems. Use only a tool already installed or already in the repo. With none, write `vulnerabilities: not run`.
4. For each vulnerability record its id (CVE or GHSA), the fixed version and its CVSS v3.1 severity: low 0.1 to 3.9, medium 4.0 to 6.9, high 7.0 to 8.9, critical 9.0 to 10.0.
5. Class each upgrade by Semantic Versioning 2.0.0: patch, minor or major. A 0.y.z package may break on any bump; treat its minor bump as major.

Grouping, one story per group:
1. Security fixes first: one story per high or critical vulnerability, or one for several that share a package.
2. Patch and minor upgrades together, per ecosystem.
3. Each major upgrade alone, in its own story.
4. A framework and the packages that must move with it (its plugins, its types) in one story.

Upgrading:
1. Run the tests before any change. A suite that fails before the upgrade is reported, not upgraded over.
2. Read the changelog or release notes for every version between the old and the new, and the migration guide for a major.
3. Change the version in the manifest. Update the lockfile with the package manager, never by hand.
4. Run the tests, the build and the typecheck. Fix what the upgrade breaks in the product's code.
5. Run the audit tool again and confirm the vulnerability is gone.
6. Commit the manifest, the lockfile and the fixes together, with a `chore(deps):` or `fix(deps):` Conventional Commit message.

## Checklist
- [ ] Each listed dependency has its current version, its target version and its bump class.
- [ ] Each vulnerability has its id, severity and fixed version.
- [ ] Each major upgrade is alone in its story.
- [ ] The lockfile was changed by the package manager and committed with the manifest.
- [ ] The tests passed before and after.
- [ ] The story's `Verify:` command runs the repo's tests.

## Output
The list, in the reply:

```
| package | current | target | bump | vulnerability | group |
|---|---|---|---|---|---|
| lodash | 4.17.20 | 4.17.21 | patch | CVE-2021-23337, high | security-1 |
| react | 17.0.2 | 18.3.1 | major | none | major-react |
```

After an upgrade: `changed_files`, each package with its old and new version, the test result before and after, and `breaking`.

## Do not
- Do not upgrade a dependency no story names.
- Do not put two major upgrades in one story.
- Do not pin around a failure by removing or skipping a test.
- Do not add a new dependency, or replace one with another, inside an upgrade story.
- Do not install an audit tool the repo does not already use; report `not run`.
- Do not write a vulnerability id or a severity from memory. Copy it from the tool's output.
