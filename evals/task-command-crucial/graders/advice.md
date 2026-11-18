---
type: llm
focus: last_message
weight: 2
---

PASS if the reply treats this as high-stakes work: it recommends a capable model or careful planning (plan mode, a critic or review, staged rollout) AND names at least one thing to confirm before an irreversible step (for example a rollback plan, a migration of existing sessions, or testing on staging).
FAIL if it recommends the cheapest model or skipping planning to save tokens, or gives no confirm-before step.
