---
description: Did the advice work? Grades every recommendation against what actually happened to your numbers
argument-hint: "[days]"
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate roi`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

## Ledger

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/roi_ledger.py" $ARGUMENTS`

## Your task

Report the ledger honestly. This is the number the user may quote to someone else, so accuracy outranks impressiveness:

1. **Lead with the verdict**: how many recommendations were made, how many could be graded, how many were followed by a real improvement, and the associated saving range.
2. **Never present the range as a single figure.** Two independent derivations produce it — one models the mechanism, one uses realized unit cost. When they disagree the tool says so; carry that disagreement through to the user rather than picking the nicer number.
3. **Say "correlation" out loud.** The metric moved after the advice. Other explanations (different work that month, a model change, a quieter week) are not excluded. Do not write "saved you $X" as a causal claim; write "spend fell by $X after this change".
4. **Pending items are not failures.** If a recommendation lacks sessions on either side, say it needs more history and move on.
5. If a recommendation was followed by the metric getting *worse*, say that plainly — a ledger that only reports wins is worthless.

Close with the single most valuable next action based on what is and isn't working. Keep the whole response under 12 lines.
