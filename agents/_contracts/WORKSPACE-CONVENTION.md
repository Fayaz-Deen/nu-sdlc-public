# Workspace Convention

Source of truth for `nu-sdlc` workspace layout, referenced from the root `CLAUDE.md`.

- Root: `$NU_SDLC_WORKSPACE_ROOT` (default `~/workspace`).
- Engagement orchestration: `$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/{engagement_name}/`.
- Source code: `$NU_SDLC_WORKSPACE_ROOT/{repo-name}/`, one clone per engagement, never shared across engagements even for the same client.
- Per-ticket orchestration nests under the engagement folder: `.../tickets/{ticket-id}/`.
- Branch naming: `initiative/{engagement_name}` for `nu-project-docs`; `feature/{ticket-id}-{slug}` for source repos.
- `engagement_name`: kebab-case, max 50 chars, pattern `^[a-z0-9]+(-[a-z0-9]+)*$`, confirmed by Nu before Stage 1.
