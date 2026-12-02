---
name: faylo-skill-cicd
description: How to decide whether a ticket needs a CI/CD pipeline change and how to make the smallest safe one. Used by the DevOps engineer when a change adds a service, build step, environment variable or container image.
---

# faylo-skill-cicd

## Applies to
Auto-loads for `faylo-devops-engineer`. Use it whenever a ticket may need a pipeline or container change.

## Method
1. Decide first whether the existing pipeline already covers the change. It does not when the change adds any of:
   - a new service,
   - a new build step,
   - a new environment variable,
   - a new container image.
   If none applies, change nothing and report `pipeline_covers_change: yes`.
2. Read the current pipeline files for this engagement's repo before editing.
3. Change only what the change needs. Keep the existing job names and order.
4. Pin every action, plugin and image to an exact version or digest. No `latest`, no floating major tag.
5. Take every secret from the secret store by reference (`${{ secrets.NAME }}` or the tool's equivalent). Never write a secret value into a config file.
6. Give every new step a failure exit: a non-zero exit stops the job.
7. Run the pipeline tool's lint or dry-run where it has one (for example `actionlint`, `docker build --check`, `glab ci lint`). Report the command and its result.
8. If the change touches a pipeline other engagements share, set `tier_tighten_to` to `async-review` or higher and say why.

## Checklist
- [ ] No secret value in any file.
- [ ] Every new step fails the job on error.
- [ ] Every action and image version is pinned.
- [ ] The lint or dry-run was run, or the reply says the tool has none.
- [ ] Only this engagement's pipeline changed.

## Output
Reply fields:

| Field | Value |
|---|---|
| `result` | `done`, `fail` or `not-run` |
| `changed_files` | list of paths |
| `pipeline_covers_change` | `yes` or `no` |
| `tier_tighten_to` | tier and reason, or empty |

## Do not
- Do not weaken, skip or mark optional a check to get a build through.
- Do not change another engagement's pipeline.
- Do not add a secret, token or password to a file, even a test one.
- Do not rewrite the pipeline when one step would do.
