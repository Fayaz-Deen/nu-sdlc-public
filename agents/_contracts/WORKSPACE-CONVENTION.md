# Workspace Convention

Source of truth for `faylo-sdlc` workspace layout, referenced from the root `CLAUDE.md`.

- Root: `$FAYLO_WORKSPACE_ROOT` (default `~/workspace`).
- Engagement orchestration: `$FAYLO_WORKSPACE_ROOT/faylo-project-docs/2026/{engagement_name}/`.
- Source code: `$FAYLO_WORKSPACE_ROOT/{repo-name}/`, one clone per engagement, never shared across engagements even for the same client.
- Per-ticket orchestration nests under the engagement folder: `.../tickets/{ticket-id}/`.
- Branch naming: `initiative/{engagement_name}` for `faylo-project-docs`; `feature/{ticket-id}-{slug}` for source repos.
- `engagement_name`: kebab-case, max 50 chars, pattern `^[a-z0-9]+(-[a-z0-9]+)*$`, confirmed by Faylo before Stage 1.
