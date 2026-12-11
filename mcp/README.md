# MCP Server Configs

One JSON file per server, in the shape of Claude Code's project `.mcp.json`
(`{"mcpServers": {"<name>": {...}}}`). No secrets: a token is written as `${ENV_VAR}`, and Claude
Code fills it in from the environment.

| File | Server | Used by |
|---|---|---|
| `stitch.json` | Google Stitch (`https://stitch.googleapis.com/mcp`), a design tool that makes screens from a text prompt | `nu-ui-designer` at Stage 07 (`nu-skill-visual-design`) |
| `figma.json` | Figma's remote MCP server (`https://mcp.figma.com/mcp`): reads the frames of a Figma file a human links | `nu-ui-designer` at Stage 07, when the story, the interview or `business-context/` links a Figma design |

## Connect a product repo

1. In the product repo run `nu-sdlc install --mcp`. It merges every file here into the repo's
   `.mcp.json`. It keeps the servers and keys already there, leaves a server of the same name
   that differs as it is (the report lists it under `skipped`), and refuses a `.mcp.json` that is
   not valid JSON. Without `--mcp`, `nu-sdlc install` never touches `.mcp.json`: a design tool sends
   prompts to an outside service, so it is never on by default.
2. A human creates the Stitch API key in Stitch, Settings, API Keys, and sets it in the shell that
   starts Claude Code: `export STITCH_API_KEY=...`. The key is the human's. It lives in the
   environment only: never in a repo, a `.mcp.json`, a story or a chat.
3. Start Claude Code in the repo and approve the `stitch` server when asked.
4. Figma needs no key: in Claude Code, `/mcp`, select `figma`, Authenticate, and sign in to Figma in the browser. The sign-in is the human's; Figma lets only the clients in its MCP catalog connect, and Claude Code is one.

Without a key, or without step 1, Stage 07 still runs: `nu-ui-designer` writes the spec from text
and reports `stitch: not-used: <reason>`. Without the Figma sign-in, a linked Figma design is read from
any screenshot or description the human gives, and the designer reports `figma: not-used: <reason>`.
