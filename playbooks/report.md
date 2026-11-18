---
description: Token & cost report from local transcripts — session, 7/30-day windows, cache efficiency, model mix, flags
argument-hint: "[today|week|month|all|session]"
allowed-tools: Bash(python3:*)
---

## Usage data (computed locally from ~/.claude/projects transcripts — no network)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/usage_report.py" $ARGUMENTS`

## Your task

Present this report to the user and coach from THEIR numbers, not generic tips:

1. Lead with the headlines: current-session cost, 30-day API-equivalent total, and cache read share.
2. Interpret the cache economics in one short paragraph: cache reads cost 10% of the input price; cache writes cost 1.25x (5-minute TTL) or 2x (1-hour TTL). A low read share means money lost to cold restarts or gaps longer than the TTL between messages.
3. Comment on model mix: if most spend is on a premium model, name 2-3 task types from their likely workflow that a cheaper model handles fine. If mix already looks sensible, say so.
4. Comment on context size: if the current session is large, quantify the per-turn tax (context tokens x input price x 0.1 when warm) and recommend /clear, /compact, or subagents as appropriate.
5. End with the 2-3 highest-impact actions for THIS user, ranked by estimated savings.

Keep it under ~20 lines of prose. Costs are API-equivalent value; on Pro/Max subscriptions they measure quota consumption, not billing. For technique details, load the token-coach:token-optimization skill.
