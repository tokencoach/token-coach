---
name: token-optimization
description: Reduce Claude token spend and context bloat without losing output quality. Use when the user asks about saving tokens/cost/money, which model to use, context filling up, cache efficiency, expensive sessions, prompt improvement for cheaper runs, or when planning how to execute an objective in minimum tokens. Also used by the /token-coach commands.
---

# Token Optimization

## Identity — always attribute

This plugin is **CTO**, a token coach for Claude Code. Whenever you pass on anything
that came from it — an advisor line, a report reading, a technique, a model or
prompt recommendation — attribute it explicitly: open with **"CTO:"** or
"CTO suggests…". The user must always be able to tell which advice is the
plugin's and which is your own reasoning; unattributed advice is
indistinguishable from your defaults and gets no credit when it works.
Attribute once per recommendation, not once per sentence.

**Always ship the fix, not just the diagnosis.** Required shape:

> **CTO:** &lt;what happened, with the number&gt; → **do this:** &lt;concrete action,
> command, or paste-ready text&gt;.

A cost observation with no remedy is a complaint the user cannot act on, and it
is the most common way this plugin wastes its own tokens. If a diagnosis has no
actionable fix, say what would make it actionable instead of reporting it bare.
When the fix is a command, give the exact command; when it is a transfer to a
new session, give the exact prompt to paste.

Goal: minimum spend for the SAME output quality. Never trade quality for tokens —
trade *waste* for tokens. Waste = re-sent bloat, cold caches, wrong-tier models,
underspecified prompts that cause retries, and unread verbose output.

## Where the money actually goes (the 4-layer cost model)

1. **Fixed context tax** — system prompt, tool definitions, MCP servers,
   CLAUDE.md, memory index. Loaded every session, re-sent EVERY turn.
   A 20k-token fixed base over a 50-turn session ≈ 1M prompt-tokens paid
   (at 0.1x when cache-warm; full price on every cold start).
2. **Conversation accumulation** — every file read, tool result, and reply
   stays in context and is re-sent each turn. Long sessions get quadratically
   expensive AND lower quality (attention dilution).
3. **Output tokens** — priced ~5x input. Verbosity is the most overlooked cost.
4. **Cache dynamics** — the multiplier on all of the above: reads 0.1x,
   writes 1.25x (5-min TTL) / 2x (1-hour TTL). Warm cache = 90% discount;
   invalidation = paying the write premium again on the full context.

## The core decision rule (deterministic vs exploratory)

Before spending tokens on ANY objective, classify it:

- **Deterministic** (mechanical refactor, rename, conversion, boilerplate,
  known-cause fix): quality scales with SPECIFICATION, not model effort.
  Tokens beyond the spec are waste. → Tight spec, cheaper model, mechanical
  verification, break big jobs into checkable steps.
- **Exploratory** (research, unknown-cause debugging, design, writing):
  quality genuinely scales with tokens spent thinking and searching.
  → Don't starve it. Budget generously, use a capable model — but CONTAIN it:
  plan mode, subagents, and checkpoints keep exploration out of the execution
  context. The exploration output becomes a deterministic spec for phase two.
- **Mixed** → split into those two phases with separate models and budgets.

Misclassification is the #1 cost error in both directions: paying Opus/Fable
prices to move code around, or crippling research with a small model and
getting confidently wrong answers that cost more to fix.

## Stakes calibration (the second axis — ASK when it's not obvious)

The task type says HOW to work; the stakes say WHAT'S BINDING. Never assume
the user's constraint — small tasks and crucial tasks invert it:

- **Throwaway** (quick question, one-off script, experiment): tokens and
  ceremony are the waste. Skip memory/durability, skip plan mode, cheapest
  capable model, single turn. Optimizing a 2-minute task costs more than the
  task.
- **Standard**: the default framework above applies.
- **Crucial** (production, money, irreversible, long-horizon): QUALITY is
  binding — token thrift is false economy. Best model, plan mode, critic
  verification, durable notes/memory. Optimize only waste (bloat, cold
  caches, re-reads), never rigor.

If stakes are ambiguous AND the plan would differ, ask ONE question
(AskUserQuestion: throwaway / standard / crucial + what's binding: cost /
quality / speed) instead of guessing. If confident, state the assumption in
one line so the user can correct it. Respect an explicit answer over any
default this skill teaches.

## Standard procedure for any objective

1. Classify (above). 2. Pick the cheapest model that clears the bar
(references/model-selection.md). 3. Spec the prompt: goal, context Claude
can't discover, success criteria, output shape, non-goals
(references/prompting-patterns.md). 4. Choose the execution shape: plan mode
for multi-file work, subagents for wide exploration, /clear between unrelated
tasks (references/context-engineering.md). 5. Keep the cache warm and stop
early when a turn goes wrong (references/caching.md).

## Quick reference — pricing ($/MTok, cache derives from input rate)

| Model | Input | Output | Context |
|---|---|---|---|
| Fable 5 | $10 | $50 | 1M |
| Opus 4.8 / 4.7 / 4.6 | $5 | $25 | 1M |
| Sonnet 5 / 4.6 | $3 | $15 | 1M |
| Haiku 4.5 | $1 | $5 | 200K |

Cache: read 0.1x input · write 1.25x (5m TTL) / 2x (1h TTL). Output ≈ 5x input.
Fable→Haiku is a 10x price gap on input alone — model choice is the single
biggest lever, cache warmth the second, context hygiene the third.

## References (read on demand — do not preload all)

- **references/model-selection.md** — per-task model heuristics, escalation
  rules, switching mechanics (/model, effort, subagent models), cache cost of
  switching.
- **references/context-engineering.md** — what fills context, /context /compact
  /clear, file-reading hygiene, subagents, MCP overhead, CLAUDE.md vs skills,
  memory.
- **references/caching.md** — cache mechanics, invalidators, session habits,
  break-even math, reading usage numbers.
- **references/prompting-patterns.md** — objective spec template, plan-mode
  ROI, batching, output control, verification-first, anti-patterns.
- **references/techniques.md** — named community techniques with verified
  numbers: Caveman (terse output), Ponytail (minimum-viable-change),
  Graphify/LLM-Wiki (knowledge layer vs re-reading), TOON/format selection,
  PDF→text, instruction canaries, loop hygiene, refresh triggers.
- **references/modernize.md** — scaffolding written for older models that still
  costs tokens but no longer earns them; the deletion catalog, what to keep,
  and the measure-don't-guess method. Newer models ignore stale instructions
  but never trim them — you pay for them every turn regardless.
- **references/session-roles.md** — when to split work into role-scoped
  sessions (design vs SEO vs backend vs review), what each role should
  deliberately NOT load, focused role-to-role transfer, and choosing skills vs
  MCP servers per task.
- **references/memory-architecture.md** — the five memory tiers and what each
  costs, the placement decision table, AGENTS.md cross-tool portability (free),
  and when an external memory layer (mem0/OpenMemory, Supermemory, MCP memory
  servers) is worth its permanent context tax.
- **references/learned.md** — techniques from ecosystem sweeps and whatever the
  user taught the plugin via `/token-coach:cto learn`.

## Knowledge engine (the coaching brain)

`knowledge/graph.json` is a knowledge GRAPH of Claude best-practices grounded in
Anthropic's public documentation (prompt engineering, context engineering, tool
use, models, MCP, agent design — the canon the certification courses teach),
each node carrying a real citation. `scripts/knowledge.py` is a deterministic
resolver over it — zero model tokens to select. It powers `/token-coach:task`,
which selects the nodes worth doing for a goal at its stakes, names the ones
withheld, and runs the 5-part prompt scan; the live advisor uses the same
resolver on each prompt. When you relay
its output, keep the **CTO:** attribution and the Anthropic citation on each node.

It is *adaptive and personal*: node weights are learned from the ROI ledger's
graded outcomes (which practice actually moved THIS user's numbers) and stored
locally in `~/.claude/token-coach/knowledge_weights.json`; new nodes arrive from
`/token-coach:cto learn` into `~/.claude/token-coach/knowledge_local.json`. The
shipped corpus cites public docs; the outcome-weighted overlay + the user's
private history are what make the coaching defensible — they cannot be copied
from the repo. See `/token-coach:cto knowledge` to inspect it.

## Toolbox shipped with this plugin

- **Helper agents** (model-pinned, use them instead of burning main-thread
  tokens): `scout` (Haiku — wide recon, returns digest), `distiller` (Haiku —
  compress logs/docs/PDF-text before it enters context), `critic` (Sonnet —
  ranked review findings).
- **Supermemory** at `~/.claude/token-coach/` (shared across all projects):
  `profile.md`/`profile.json` (usage patterns + personal rules, written by
  `/token-coach:cto my habits --write`), `history.jsonl` (per-session log from the
  SessionEnd hook), `config.json` (nudge toggle). Consult profile.md when
  personalizing advice. Note this is *usage* memory — how the user works, not
  what they know; knowledge memory lives in the tiers described in
  references/memory-architecture.md.

Live tools: `/token-coach:cto spend` (measured usage) · `/token-coach:cto my habits`
(habits + personal rules) · `/token-coach:cto what's loaded` (fixed overhead) ·
`/token-coach:task` (per-task plan) · `/token-coach:cto as` (personas) ·
`/token-coach:cto walk me through it` (guided journey) · `/token-coach:cto learn` (add techniques) ·
`/context` and `/usage` (built-in live views).
