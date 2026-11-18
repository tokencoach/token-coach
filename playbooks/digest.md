---
description: This week's spend vs last week, cache health, and the ROI ledger's net line in one compact card
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate digest`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Digest

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/weekly_digest.py"`

## Your task

**Relay the digest above verbatim and stop.** It is already final: one headline,
one action, then the table. Do not reformat it, do not summarise it, do not add
a preamble or a sign-off.

This command runs on a weekly schedule, so every re-formatting pass is a model
bill paid forever for a table the script already laid out. Paying tokens to
restyle deterministic output is precisely the waste this product exists to find,
and doing it in our own digest would be indefensible.

The only thing to add is a reply to whatever the user asked alongside it, if
anything. If they asked nothing, say nothing further.
