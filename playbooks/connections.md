---
description: Visual map of everything this session reaches — MCP servers, hooks, CLIs, GitHub, credentials, and the memory tiers
argument-hint: "[--open]"
allowed-tools: Bash(python3:*), Read
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate connections`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Scan + render

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/connections.py" --html "$HOME/.claude/token-coach/connections.html"`

## Your task

The infographic is already written to `~/.claude/token-coach/connections.html` — the script renders it deterministically, so **do not rebuild the HTML yourself**; that would cost tokens for something already done for free.

1. **Give the user the file path** and tell them to open it (or use SendUserFile to surface it directly, which is better — it renders inline).
2. **Read the terminal summary above and say the two or three things that matter**, as CTO, each with its fix:
   - Any `[inline secret]` MCP warning — a credential sitting in plaintext config. Say to rotate it if ever exposed and prefer an env-var reference. Never print the value.
   - MCP servers whose tools aren't used in this project — each one's tool definitions sit in context every turn. The fix is to disable per-project; `/context` gives the exact live cost.
   - Hooks not owned by CTO — they run on every session and inject whatever they print. Worth the user knowing what they are.
   - A Tier-1 memory total that looks heavy — the fix is to move procedures into skills.
3. If everything is clean, say so in one line rather than manufacturing concern.

Keep it under 8 lines. Attribute as **CTO:** and always pair a finding with its fix, per the skill's Identity rule. Nothing in this scan leaves the machine, and credential values are never read — say that once if the user seems unsure.
