# Context Engineering — pay for signal, not residue

Context = system prompt + tool definitions + MCP servers + CLAUDE.md/memory +
every message, file read, and tool result so far. ALL of it is re-sent on
EVERY turn (0.1x when cache-warm, full price when cold). Long context also
*degrades quality* — attention dilutes and instructions get lost — so bloat
costs twice.

## Inspect before optimizing

- `/context` — live breakdown: system prompt, tools, MCP, memory, messages.
- `/usage`: spend and cache health, with attribution by skill, subagent and MCP server.
- `/token-coach:cto spend` — measured history; `/token-coach:cto what's loaded` — fixed
  overhead scan.

## The big three habits

1. **/clear between unrelated tasks.** The cheapest button in the product.
   Carrying 80k tokens of task A into task B pays task-A tax on every task-B
   turn and worsens task-B answers. Rule: new objective + no needed carryover
   context = /clear (or a fresh session).
2. **/compact at checkpoints, on your terms.** Compaction rewrites history
   into a summary — good at natural boundaries ("plan approved, now build"),
   disruptive when auto-triggered mid-task at the context ceiling. Compact
   deliberately before it compacts you. (Also: compaction rewrites context =
   next turn is a full cache re-write; do it at boundaries, not rapid-fire.)
3. **Subagents for wide exploration.** A subagent burns tokens in ITS OWN
   context and returns only a summary to the main thread. "Find where X is
   handled across the repo" as a subagent costs the summary; done inline it
   permanently adds every searched file to your context. Cold-start cost means
   it pays off for wide/parallel work, not single greps.

## File & tool-result hygiene

- Don't paste file contents Claude can read from disk — reference paths.
- Read narrow: offsets/limits for big files, grep to locate before reading.
- Don't re-read files already in context; don't cat entire logs — filter
  (`grep`, `tail`) so only the relevant lines enter context.
- Long command output (builds, test runs) → pipe through filters; thousands of
  lines of passing-test noise is pure per-turn tax afterwards.

## Fixed overhead: CLAUDE.md, MCP, memory

- **CLAUDE.md budget ~300 lines.** It loads every session, forever. Keep:
  constraints, commands, conventions Claude can't infer. Move procedures and
  how-tos into **skills** — loaded only when relevant, near-zero idle cost
  (name + description only).
- **MCP servers are permanent residents**: every enabled server's tool
  definitions sit in context whether used or not (hundreds to thousands of
  tokens per tool). Disable servers per-project; prefer deferred/on-demand
  tool loading where available. `/context` shows the real number.
- **Memory beats re-explaining.** Durable facts (stack, preferences, gotchas)
  written once to CLAUDE.md/memory cost their size; re-explaining them in chat
  costs that AND pollutes the transcript every session.

## Session lifetime

Quality and economics both degrade past ~60-70% of the window: more auto-
compaction risk, diluted attention, bigger per-turn tax. For long projects:
finish a milestone → write state to a file (or memory) → /clear → continue
with the state file as the seed. Parallel sessions (worktrees) with clean
per-task contexts beat one giant session doing everything.
