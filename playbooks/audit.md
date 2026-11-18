---
description: Audit fixed context overhead — CLAUDE.md, @-imports, MCP servers, hooks, memory — and recommend what to trim
allowed-tools: Bash(python3:*), Read
---

## Context overhead data (local scan)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/context_audit.py"`

## Your task

Interpret the audit for the user:

1. Explain the fixed tax in one paragraph: everything listed loads into EVERY session and is re-sent every turn — at 10% input price while the cache is warm, at full price (plus a 1.25-2x write premium) after every cache expiry or invalidation. Estimated tokens ≈ chars/4.
2. Flag the heavy items specifically: any CLAUDE.md beyond ~300 lines; MCP servers whose tools aren't used in this project (each server's tool definitions occupy context permanently); large @-imports; stale memory.
3. Recommend concrete moves with the reasoning attached:
   - Procedural/how-to content in CLAUDE.md -> move into a skill (skills load on demand and cost nothing until used; CLAUDE.md is paid every session).
   - MCP servers unused in this project -> disable per-project.
   - Duplicated or obvious instructions ("write clean code") -> delete; they buy nothing.
4. Remind the user: /context inside a session shows the exact live breakdown including system prompt and MCP tool definitions (which this offline scan can only estimate), and /usage shows spend and cache health.

If you have Read access and something looks suspicious (e.g. a huge CLAUDE.md), read it and point at the specific sections worth moving or deleting. Ask before assuming any MCP server is unused — the user may need it. Note: this scan covers standard CLI config locations; desktop-app-managed connectors may not appear in the file scan even though they still occupy context (check /context).
