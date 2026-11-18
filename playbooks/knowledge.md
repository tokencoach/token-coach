---
description: CTO's knowledge engine — see what best-practices it knows, which have worked for you, and any recurring task worth a skill
argument-hint: "[graph|skills|refresh]  (default: graph)"
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate knowledge`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Refresh outcome weights from the ROI ledger, then show the graph

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" learn`

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" graph`

## Recurring tasks worth turning into a skill

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" skill-suggest`

## Your task

Explain, as **CTO**, what the user is looking at — this is the coaching brain, not just a list:

1. **What it is, in two lines.** A knowledge graph of Claude best-practices grounded in Anthropic's own documentation (the same canon the certification courses teach), each node carrying a real citation. CTO selects from it automatically whenever you run `/token-coach:task` or `/token-coach:task`, ranked by what has actually moved *your* numbers.
2. **What the marks mean.** `*` = a practice CTO reinforced because acting on it produced a graded improvement in your history; `↓` = decayed (it didn't help you); `+` = something you taught it via `/token-coach:cto learn`. If there are no weights yet, say plainly that the adaptive layer starts once the ROI ledger has graded results — don't imply personalization that hasn't happened.
3. **The recurring-task finding**, if any: name the top recurring shape and that a skill would stop the re-specification tax. If none, say so in one line.
4. Close with the single most useful next command for where they are — usually `/token-coach:task <goal>` (to see the graph applied to a real task) or `/token-coach:cto learn <url>` (to teach it something new).

Keep it under 10 lines. Attribute as **CTO:** and pair any finding with its fix.
