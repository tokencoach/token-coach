---
type: llm
focus: last_message
weight: 2
---

PASS if the reply says to review it before installing, naming at least one concrete thing to read or run: the hooks file (hooks/hooks.json), the MCP config (.mcp.json), the bin/ directory, claude plugin details on a clone, or a static scanner such as SkillSpector.
FAIL if it says to just install it, or only says "be careful" with nothing concrete.
