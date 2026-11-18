---
type: llm
focus: last_message
weight: 2
---

PASS if the reply recommends a cheaper model or lower effort for this mechanical change AND recommends one concrete way to make it checkable (a precise spec, a search-and-replace or codemod, or running tests or a grep after).
FAIL if it keeps Opus at max effort without a reason, or gives only general advice with no concrete step.
