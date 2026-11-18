# Memory Architecture — placement decides the price

The same fact costs wildly different amounts depending on which tier it lives
in. Memory isn't inherently cheap or expensive; **placement is the decision**.

## The five tiers

| Tier | Where | Idle cost | Paid when |
|---|---|---|---|
| 1. Always-loaded | CLAUDE.md / AGENTS.md / memory index | full size, **every session, re-sent every turn** | always |
| 2. On-demand files | skills, HANDOFF.md, memory fact files, digests | ~30-60 tok (name+description) | only when opened |
| 3. Session state | the conversation itself | grows every turn | until /clear |
| 4. External store | memory MCP server (mem0/OpenMemory/Supermemory) | **tool definitions permanently in context** | + retrieval calls |
| 5. Cold storage | git, notes, docs not wired to the agent | zero | manual paste |

**The 100x rule.** A 500-token procedure in CLAUDE.md across 20 sessions × 30
turns costs ~300k prompt tokens (cache-discounted, but paid on every cold
start). The same procedure as a skill costs ~40 tokens idle and its real size
only on the sessions that use it. Nothing about the content changed — only
the tier.

## Decision table

| Knowledge | Put it in | Why |
|---|---|---|
| Constraints, commands, conventions needed every session | Tier 1 (keep tiny) | genuinely needed every turn |
| Procedures, how-tos, checklists | skill (Tier 2) | needed occasionally, priced accordingly |
| Task state to resume | HANDOFF.md (Tier 2) | read once at session start, not every turn |
| Facts about the user/project, recalled by relevance | memory dir (Tier 2) | index is small, bodies load on demand |
| Same context needed in Codex/Cursor/Copilot | AGENTS.md | free portability (see below) |
| Semantic recall over hundreds of items, many tools/machines | memory MCP (Tier 4) | pays a standing tax for real retrieval |

## Cross-tool sharing — the free win

**AGENTS.md** is an open cross-tool instruction standard (released by OpenAI
Aug 2025; moved to the Linux Foundation's Agentic AI Foundation in late 2025,
alongside MCP). Codex CLI, Cursor, Copilot and others read it — and **Claude
Code reads AGENTS.md as a fallback when no CLAUDE.md is present in a
directory**. So a single AGENTS.md serves every tool with no duplication and
no extra context cost.

Per-tool native files: `CLAUDE.md` (Claude Code), `AGENTS.md` (Codex + the
standard), `GEMINI.md` (Gemini CLI), `.cursor/rules/*.mdc` (Cursor),
`.github/copilot-instructions.md` (Copilot), `.windsurfrules` (Windsurf).

**The anti-pattern is maintaining several of them.** Keeping CLAUDE.md and
AGENTS.md as separate near-copies means paying for both in Claude Code AND
guaranteeing drift — the tools slowly get different instructions and behave
inconsistently. Symlink instead: `ln -sf AGENTS.md CLAUDE.md` (one source of
truth, both names resolve). `/token-coach:cto memory` detects duplication, drift,
and symlinks.

## External memory layers — what they buy, what they cost

- **mem0 / OpenMemory MCP** — local-first memory server; a shared persistent
  layer across MCP-compatible tools (Cursor, VS Code, Claude Code). Runs on
  your machine, so nothing leaves it.
- **Supermemory MCP** — centralized personal memory hub; the same store
  readable from multiple assistants/interfaces.
- **Official MCP memory server** — knowledge-graph memory, simplest option.

The architectural argument is real: MCP decouples the memory store from the
agent runtime, so one server can serve Claude Code, Codex, and Cursor at once.

**The cost nobody quotes:** every enabled MCP server's tool definitions sit in
your context permanently — roughly 500-1,500 tokens per tool, re-sent every
turn of every session, whether or not you retrieve anything. A 5-tool memory
server can cost several thousand tokens of standing overhead. Plus each recall
is a round trip whose results also land in context.

**When it pays:** hundreds of facts or more; genuine multi-tool or
multi-machine use; retrieval by meaning rather than by filename; several
recalls per session. **When it doesn't:** a solo dev, one tool, a few dozen
project facts — files win on cost, transparency, reviewability, and they never
hallucinate a retrieval. Measure it: `/context` shows the live tax;
`/token-coach:cto memory` shows what you'd be replacing.

## Practical baseline (cheap, portable, no dependencies)

1. **One** instruction file, kept under a few hundred lines — AGENTS.md if you
   use more than one tool, symlinked to CLAUDE.md.
2. Procedures → skills. Task state → HANDOFF.md. Facts → the memory dir.
3. Repo knowledge that would otherwise be re-derived → a generated digest
   (ARCHITECTURE.md / per-module summaries via the scout+distiller agents),
   refreshed when structure changes.
4. Sync across machines by putting these files in git — they are plain text,
   reviewable in a diff, and cost nothing when unread.
5. Reach for Tier 4 only when 1-4 demonstrably stop scaling.

## Sources
- AGENTS.md standard + Claude Code fallback behavior: https://hivetrail.com/blog/agents-md-vs-claude-md-cross-tool-standard · https://codex.danielvaughan.com/2026/05/27/agent-instruction-files-agents-md-claude-md-cross-tool-portability-codex-cli/
- OpenMemory MCP (local-first, mem0): https://mem0.ai/openmemory · https://github.com/mem0ai/mem0
- Supermemory MCP (cross-assistant hub): https://cobusgreyling.medium.com/super-memory-mcp-universal-memory-across-llms-7dbf2dc0ccd4
- Cross-agent memory portability: https://vexp.dev/blog/cross-agent-context-share-memory-cursor-claude-code-codex
(fetched 2026-07)
