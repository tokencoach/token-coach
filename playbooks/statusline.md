---
description: Install the token-coach statusline — model, context %, cache warmth, session cost — into Claude Code
allowed-tools: Read, Edit, Write, Bash(python3:*), Bash(echo:*)
---

## Resolved plugin root

!`echo "${CLAUDE_PLUGIN_ROOT}"`

## Statusline self-test (what it will look like)

!`echo '{"model":{"display_name":"Demo"},"cost":{"total_cost_usd":1.23}}' | python3 "${CLAUDE_PLUGIN_ROOT}/scripts/statusline.py"`

## Your task

Install the statusline for the user:

1. Read `~/.claude/settings.json` (treat a missing file as `{}`).
2. If a `statusLine` is already configured, show the existing value and ask the user before replacing it.
3. **Install via the version-proof shim, not the plugin path.** The plugin lives in a versioned cache directory, so writing that path into settings.json silently breaks on the next update. Instead write `~/.claude/token-coach/statusline.py` containing a small launcher that globs `~/.claude/plugins/cache/*/token-coach/*/scripts/statusline.py`, picks the highest version, and `runpy.run_path`s it — wrapped so any failure prints nothing and exits 0. Then point settings.json at the shim:

```json
"statusLine": {
  "type": "command",
  "command": "python3 \"/Users/<you>/.claude/token-coach/statusline.py\"",
  "padding": 0,
  "refreshInterval": 30
}
```

4. Write the file back, preserving all other settings, then pipe a sample payload through the shim to prove it renders before telling the user it works.
5. Tell the user: the statusline appears at the bottom of the Claude Code prompt and shows `model | ctx N% (used/window) | cache warm 42m | $session-cost`. The cache segment counts down to when the prompt cache expires (an hour on a plan, five minutes on an API key) and, near the end or once cold, shows how much the next reply would re-read. `refreshInterval` keeps that countdown moving while the session is idle, which is exactly when it matters. On Claude Code older than 2.1.251 the segment shows a percentage instead. Context % is estimated from the last API call in the transcript; cache % is the share of the last prompt served from cache (green ≥70%, the cheap zone). It refreshes as the conversation progresses.
