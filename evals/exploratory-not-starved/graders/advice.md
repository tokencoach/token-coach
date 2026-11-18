---
type: llm
focus: last_message
weight: 2
---

PASS if the reply advises keeping a capable model for this unknown-cause debugging (not switching to the smallest model) AND suggests at least one way to contain the cost, such as plan mode, subagents for exploration, checkpoints, or switching down only once the cause is known.
FAIL if it recommends switching to Haiku for the investigation itself, or gives no way to contain cost.
