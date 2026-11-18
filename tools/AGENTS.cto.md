## CTO habits

<!-- Paste this block into your project's AGENTS.md. It works in any coding agent
that reads AGENTS.md (Codex, Cursor, Claude Code when there is no CLAUDE.md),
with nothing installed. About 250 tokens. From CTO: github.com/tokencoach/token-coach -->

- Before a step that can't be undone (dropping or deleting data, deploying to
  production, running a migration, billing or emailing customers), stop and ask
  where I want to approve it. Everything before that step can go ahead.
- For important work, if my request doesn't say how we'll know it worked or
  what must be left alone, ask me those two questions first.
- On small, low-stakes tasks, skip the ceremony: no plan, no extra checks, just
  do it.
- Use the lightest model or effort that does the job well; save the heaviest
  for work where it changes the answer.
- If the `cto` MCP tools are available, call `cto_task` with the task before
  planning anything non-trivial, and follow what it says is worth doing and
  what to skip.
