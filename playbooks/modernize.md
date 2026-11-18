---
description: Find setup written for older models that still costs tokens but no longer earns them
allowed-tools: Bash(python3:*), Read, Edit, Write, Grep
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate modernize`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Current fixed overhead

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/context_audit.py"`

## Your task

Read `${CLAUDE_PLUGIN_ROOT}/skills/token-optimization/references/modernize.md` for the deletion catalog, then audit this user's actual setup files.

1. **Read what's there**: global `~/.claude/CLAUDE.md`, project `CLAUDE.md`/`AGENTS.md`/`CLAUDE.local.md`, and any rulebook the audit surfaced. Read them properly — this analysis is worthless on filenames alone.

2. **Open with the correction, because it's the reason this command exists**: newer models ignore stale scaffolding but *still charge for it* — the tokens ship in the prefix every turn regardless. And instructions written to overcome older models' reluctance now overtrigger, so stale setup degrades output while costing money.

3. **Produce a deletion list, quoting the actual text.** For each: the quoted line, why it stopped earning, estimated per-session tokens (~chars/4), and DELETE / SOFTEN / KEEP. Rank by tokens saved. Be specific — "trim your CLAUDE.md" is useless; quoting the exact `CRITICAL: you MUST always...` line is actionable.

4. **Defend what should stay.** Explicitly list what you are *not* touching and why (project facts, constraints, non-goals, real decisions). A modernize pass that only deletes is as dangerous as one that never runs — the test is "would a competent new teammate need to be told this?"

5. **Give the measurement method, not just the edit**: baseline with `/token-coach:cto what's loaded`, delete a block, re-run 2-3 representative tasks, compare quality, restore only the sentence that mattered. Deletion is the experiment; rewriting cleverly is not.

6. **Offer to apply** the DELETE/SOFTEN items — show the exact diff and get a yes before writing. Never edit these files unprompted.

Close with the projected recurring saving: tokens per session × their typical sessions per month, in tokens and dollars. Attribute as **CTO:** per the skill's Identity rule, and always pair each finding with its fix.
