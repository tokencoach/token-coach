---
description: Install curated standing-instruction packs (output discipline, honesty, canary, token discipline) into CLAUDE.md/AGENTS.md
argument-hint: "[pack names, or blank to choose]"
allowed-tools: Bash(python3:*), Read, Write, Edit, Bash(ls:*)
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate rules`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

The user wants standing instruction rules installed: **$ARGUMENTS**

Read `${CLAUDE_PLUGIN_ROOT}/skills/token-optimization/references/rulepacks.md` for the pack catalog, then:

1. **Check what exists first.** Read `~/.claude/CLAUDE.md`, the project's CLAUDE.md/AGENTS.md, and look for a personal rulebook file in the project root (e.g. `fable-brain.md`). If a rulebook exists, offer to reference it rather than duplicating rules — one source of truth. If a previous `## token-coach rules` block exists, this install replaces it, never stacks.
2. **Offer choices** (AskUserQuestion): which packs (multiSelect: output-discipline · honesty · canary · token-discipline · workflow-safety), and where to install (global `~/.claude/CLAUDE.md` = every project · project CLAUDE.md/AGENTS.md = this project; prefer AGENTS.md if it's the file that exists). If they chose the canary pack, ask what name/handle Claude should address them by.
3. **Show the exact block before writing** — fenced, under a `## token-coach rules (v<date>)` heading, with the total token estimate (~chars/4) stated honestly. Get a yes.
4. **Write it**, replacing any previous token-coach rules block. Confirm in one line: where, how many rules, ~token cost per session.
5. **Coach in two lines max**: the canary's real function (drift detection — if the greeting/style slips, instructions have fallen out of attention: re-pin or /compact), and that /token-coach:cto my habits can add data-driven personal rules on top.

Never exceed ~25 total rule lines in the target file — if the packs plus existing rules would, say so and help prune first.
