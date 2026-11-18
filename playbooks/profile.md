---
description: Your personal usage profile — behavioral patterns, habits, and data-driven personal rules mined from local transcripts
argument-hint: "[days] [--write]"
allowed-tools: Bash(python3:*), Read, Edit, Write
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate profile`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Profile data (mined locally — nothing leaves this machine)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/usage_profile.py" $ARGUMENTS`

## Your task

This is the "understand the black box" feature: turn the numbers above into insight and durable personalization.

1. **Narrate the profile in natural language** — 4-6 sentences, plain words, no table-reading. Lead with the single most expensive habit you can see, then the healthiest habit worth keeping. Connect behavior to money ("your {N} quick restarts each rebuilt the cache from zero — roughly $X of pure re-write").
2. **Walk the suggested personal rules** — each one is derived from their actual data; explain the top 2 in one line each.
3. **Offer choices** (AskUserQuestion, one question, multiSelect):
   - "Save profile as supermemory" → re-run the script with `--write` (adds `~/.claude/token-coach/profile.md` + `profile.json`, shared across every project on this machine so any session can consult it).
   - "Add the rules to my global CLAUDE.md" → show the exact block first inside a fenced snippet under the heading `## token-coach personal rules (generated <date>)`, get their look, then append to `~/.claude/CLAUDE.md` — replacing any previous token-coach-generated block rather than stacking duplicates.
   - "Both" / "Neither, just the analysis"
4. Execute their choice and confirm what was written where in one line each.

Rules blocks in CLAUDE.md are paid every session (~30-60 tokens per rule) — only rules that change behavior earn their place; if a suggestion looks generic rather than personal, drop it rather than write it.
