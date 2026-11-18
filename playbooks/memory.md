---
description: Audit your memory architecture — what's remembered, what it costs per session, and whether it's portable across tools
allowed-tools: Bash(python3:*), Bash(ln:*), Read, Write, Edit
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate memory`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Memory audit (local scan)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/memory_audit.py"`

## Your task

Turn the scan into an architecture recommendation. The framing that matters: **memory isn't free or expensive — placement decides which.** The same fact costs 100x more in Tier 1 than Tier 2 over a month.

1. **State the current architecture in 2-3 sentences** — what's always loaded, what's on demand, what's portable. Lead with the number that matters: total Tier 1 tokens and what that compounds to across sessions.

2. **Call out misplacements specifically.** The common ones:
   - Procedures/how-tos in CLAUDE.md → belong in a skill (paid every session vs paid when used)
   - Duplicated CLAUDE.md + AGENTS.md → paying twice AND guaranteed to drift; symlink one to the other
   - A memory MCP server whose recall you rarely use → permanent tool-definition tax for occasional value
   - Task state in CLAUDE.md → belongs in HANDOFF.md
   - Nothing on demand at all → everything is being paid for every session

3. **Cross-tool sharing.** If they use (or might use) Codex, Cursor, Copilot, or Gemini alongside Claude Code, explain the free win: AGENTS.md is the Linux Foundation cross-tool standard and **Claude Code reads it as a fallback when no CLAUDE.md exists**, so one file can serve every tool with zero duplication and zero extra context cost. Offer to run `ln -sf CLAUDE.md AGENTS.md` (or the reverse) — ask first, and check for an existing file before overwriting. If they only use Claude Code, say so and skip it rather than adding a file they don't need.

4. **Only if they ask about semantic/cross-machine memory** (Supermemory, mem0/OpenMemory, MCP memory servers): read `references/memory-architecture.md` from the token-optimization skill and give the honest trade — those buy retrieval and cross-tool/cross-machine reach at a permanent per-session context cost, and are worth it above roughly a few hundred facts or when several tools genuinely need the same recall. Below that, files win on both cost and reliability.

5. **End with the single highest-value move** for their setup, with the reasoning in one line. If the architecture is already sound, say that plainly instead of inventing work.

Never write to CLAUDE.md, AGENTS.md, or create symlinks without showing the exact change and getting a yes first.
