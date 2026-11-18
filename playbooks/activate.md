---
description: Activate, check, or release your token-coach subscription license
argument-hint: "[license-key | status | deactivate]"
allowed-tools: Bash(python3:*)
---

## License state

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" ${ARGUMENTS:-status}`

## Your task

Relay the result in one or two lines, plainly:

- **Activated** — confirm the plan name and that paid commands are now available. Suggest `/token-coach:cto walk me through it` as the next step.
- **Activation failed** — say what the service reported (wrong key, seat limit reached, expired subscription) and the concrete fix. Never invent a reason the service didn't give.
- **Status shown** — report plan and validity. If licensing is off in this build, say the plugin is running fully free and stop.
- **Deactivated** — confirm the seat is released and can be used on another machine.

The license lives at `~/.claude/token-coach/license.json` (never in the repo, never in transcripts). Validation is cached for a day and tolerates being offline for a week, so normal use costs no latency. If the licensing service is unreachable, work continues — a billing outage must never block a coding session.
