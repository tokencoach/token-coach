---
description: Spend and cache-health trends over time, charted from your session history
argument-hint: "[days]"
allowed-tools: Bash(python3:*)
---

## Trend data (from ~/.claude/token-coach/history.jsonl — local only)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/trends.py" $ARGUMENTS`

## Your task

Read the movement, not the snapshot — that's what this command adds over /token-coach:cto spend:

1. **Direction first**: is spend rising, falling, or flat, and is the change explained by more work or by worse habits? (More sessions at the same cache health = more work. Same sessions with falling cache % = habits.)
2. **Cache trajectory**: if the cache sparkline is degrading over the window, name it — that's compounding money.
3. **Spike anatomy**: for the biggest session in the window, say in one line whether it looks like legitimate heavy work (big output, warm cache) or waste (cold cache, premium model on routine work).
4. End with one sentence: what to keep doing, what to change. If history is still thin (few days), say the chart gets useful with time and stop — don't over-read noise.

Keep the whole response under 12 lines. Costs are API-equivalent; on Pro/Max that's quota, not a bill.
