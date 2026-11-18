# Learned techniques

Cards added by research sweeps and `/token-coach:cto learn`. Same rules as the
core library: verified sources, honest numbers, directional not gospel.
(Seeded by ecosystem sweep, fetched 2026-07.)

## Just-in-time context (Anthropic's own guidance)
- **Claim:** the guiding principle of context engineering is "the smallest set
  of high-signal tokens that maximizes the likelihood of the desired outcome."
  Instead of preloading data, keep lightweight identifiers (paths, queries,
  links) and load content via tools at the moment it's needed.
- **When:** always — this is the umbrella principle behind scout/distiller,
  narrow reads, and referencing paths instead of pasting.
- **How:** store references, not contents; write targeted queries against big
  data instead of ingesting it; let sub-agents return short summaries.
- **Source:** https://www.anthropic.com/research/effective-context-engineering-for-ai-agents (fetched 2026-07)

## Structured notes + session handoff (beats lossy /compact)
- **Claim:** auto-compaction decides what to keep; a deliberate handoff note
  decides better. Community "Handoff" skill formalizes it; Anthropic's guidance
  is the same shape: store structured notes OUTSIDE the window, reinitialize
  with them.
- **When:** ending a work block on a long-running project; before /clear on a
  task that continues tomorrow.
- **How:** before clearing, write STATE.md: decisions made, unresolved issues,
  next steps, key file paths, gotchas learned. New session starts by reading
  it (~1-2k tokens) instead of inheriting 100k of history.
- **Cost math:** a 2k-token handoff note replaces re-sending (and re-deriving)
  tens of thousands of tokens of history every turn.
- **Source:** https://www.mindstudio.ai/blog/5-claude-code-skills-cut-token-costs-70-percent-benchmarked (fetched 2026-07)

## Intent layer / codebase context files
- **Claim:** replace raw code-scanning with maintained, structured summaries of
  what each module IS and WHY — the agent consults the map before touching
  territory. Community benchmarks credit large savings on repeated exploration.
- **When:** repos you work in weekly; team codebases with recurring onboarding.
- **How (plugin-native):** have scout+distiller generate per-module digests
  once (ARCHITECTURE.md + module summaries with paths and rationale); link
  from CLAUDE.md; refresh when structure changes. Kin of Graphify/LLM-Wiki
  (see techniques.md) without extra tooling.
- **Source:** https://www.mindstudio.ai/blog/5-claude-code-skills-cut-token-costs-70-percent-benchmarked (fetched 2026-07)

## Tool-output compression at the source (RTK pattern)
- **Claim:** intercept/wrap CLI commands so only compressed output reaches the
  context window (the "RTK" skill's approach) — test runs, builds, and greps
  are the biggest raw-bulk offenders.
- **When:** any session with heavy command output; CI-log triage.
- **How (no extra tooling):** pipe deliberately — `pytest -q 2>&1 | tail -30`,
  `grep -c` before `grep -l` before reading matches; ask for "failures only";
  or run the command inside the distiller agent and keep only its digest.
- **Cost math:** a 3k-line passing-test log ≈ 20-30k tokens that would be
  re-sent every remaining turn. Filtered to failures: usually <500 tokens.
- **Source:** https://www.mindstudio.ai/blog/5-claude-code-skills-cut-token-costs-70-percent-benchmarked (fetched 2026-07)

## Persistent review graph (6.8x cheaper reviews)
- **Claim:** community "Code Review Graph" builds a persistent knowledge graph
  of the codebase once, then scopes each review to the delta + affected
  neighbors — benchmark claims ~6.8x lower review token cost vs full-context
  review.
- **When:** recurring reviews on the same repo; PR pipelines.
- **How (plugin-native approximation):** first review builds module digests
  (see intent layer); later reviews send the critic agent only the diff + the
  digests of touched modules, not the tree.
- **Source:** https://www.mindstudio.ai/blog/5-claude-code-skills-cut-token-costs-70-percent-benchmarked (fetched 2026-07)

## LLMLingua-family prompt compression (research-grade, pipeline-side)
- **Claim:** Microsoft's LLMLingua/LongLLMLingua/LLMLingua-2 drop
  low-information tokens using a small model's perplexity signal: 2-5x
  compression on instructions, 5-20x on RAG context, typically <2% quality
  drop on QA benchmarks (CoQA/HotpotQA/TriviaQA); LongLLMLingua improved
  NaturalQuestions accuracy up to 21.4% with ~4x fewer tokens.
- **When:** YOUR OWN API pipelines feeding big retrieved contexts — RAG,
  batch document processing. NOT for interactive Claude Code sessions (the
  compressor is an extra moving part; use distiller/just-in-time instead).
- **How:** `pip install llmlingua`, compress retrieved chunks before the API
  call; keep instructions/question uncompressed; A/B quality before trusting.
- **Sources:** https://www.microsoft.com/en-us/research/blog/llmlingua-innovating-llm-efficiency-with-prompt-compression/ · https://arxiv.org/pdf/2310.06839 (fetched 2026-07)

## Setup hygiene: .claudeignore, lean CLAUDE.md, scoped rules
- **Claim:** community consensus numbers: keep CLAUDE.md well under ~500
  tokens of always-on content; one documented case cut always-loaded rule
  overhead 41% by converting procedure-heavy rules into on-demand skills and
  scoping directory-specific rules to their directories.
- **When:** every project; re-audit quarterly (/token-coach:cto what's loaded automates
  the scan).
- **How:** .claudeignore for build artifacts/vendored dirs; CLAUDE.md keeps
  only constraints + commands + conventions; procedures -> skills; per-area
  rules -> scoped locations so they load only when relevant.
- **Sources:** https://buildtolaunch.substack.com/p/claude-code-token-optimization · https://techconcepts.org/blog/claude-code-token-optimization (fetched 2026-07)

## Batch API for offline work (-50%)
- **Claim:** Anthropic's Message Batches API processes non-interactive
  requests at 50% of standard prices (most complete within an hour, max 24h).
- **When:** your own API workloads with no latency need: bulk classification,
  dataset processing, eval runs, nightly report generation. Not applicable
  inside interactive Claude Code sessions.
- **How:** submit up to 100k requests per batch via `/v1/messages/batches`;
  poll; collect by custom_id. Combine with prompt caching for shared prefixes.
- **Source:** https://platform.claude.com/docs/en/build-with-claude/batch-processing.md (fetched 2026-07)

## Headroom (context bar) — overlaps this plugin's statusline
- **What:** `henchmarketing-rgb/headroom` puts a context-usage bar in the
  Claude Code statusline (`████████░░ 78.3%`). A PostToolUse hook fires after
  Bash/Agent/Write calls, reads the real session JSONL (not an estimate),
  tracks the live model (so a mid-session switch doesn't skew the ceiling —
  it knows `[1m]` variants are 1M), and is per-directory so parallel windows
  don't bleed. Python 3, install script, Claude Code only.
- **Verdict for us:** same data source and the same model-aware ceiling logic
  token-coach's statusline already uses — plus we add cache warmth and session
  cost, and our advisor acts on the number instead of only displaying it. Its
  PostToolUse refresh updates mid-turn (ours refreshes when the statusline
  redraws), and its bar rendering was worth borrowing. Not needed as a
  dependency; running both would just duplicate the same statusline slot.
- **Name collision warning:** several unrelated tools are called "headroom" —
  a macOS menu-bar quota monitor (patwalls), a Windows usage monitor
  (tesuheee), headroom-desktop, and headroomlabs' proxy. Only the first is
  the context bar.
- **Source:** https://github.com/henchmarketing-rgb/headroom (fetched 2026-07)

## Limit-resilience routing (the "OpenRouter continues when limits hit" pattern)
- **Claim:** two working paths give Claude Code automatic continuation when a
  provider rate-limits or a plan window exhausts. (1) **OpenRouter's Claude
  Code integration**: point `ANTHROPIC_BASE_URL` at OpenRouter; requests fail
  over between multiple Anthropic-serving providers on rate-limit, moderation,
  or downtime — you're billed only for the model that actually ran. (2)
  **Claude Code Router (CCR)**: community OSS proxy that routes per task type
  across providers (OpenRouter, DeepSeek, Ollama, Gemini) with configurable
  fallback chains; mid-session switches carry the full conversation to the
  new provider.
- **When:** API-billed power users and CI pipelines that cannot stall.
- **Honest caveats:** this is a *separate paid pipe*, not free extension of a
  Pro/Max subscription — plan quota and API billing don't mix. A provider or
  model switch means the entire context is re-sent cold (full cache re-write)
  and Anthropic-side cache pricing may not carry through the proxy. Non-Claude
  fallback models change output quality and tokenization mid-task. Use for
  continuity of *availability*, not as a cost optimization — and check current
  provider terms yourself before wiring it into anything important.
- **Cheap alternative inside plan limits:** /token-coach:handoff + /clear +
  a cheaper model via /model gets continuity for zero extra infrastructure.
- **Sources:** https://openrouter.ai/docs/cookbook/coding-agents/claude-code-integration · https://openrouter.ai/blog/insights/model-routing/ · https://devtools.shingoirie.com/blog/en/claude-code-router-model-switching-guide/ (fetched 2026-07; **404 as of 2026-09-12** — kept for provenance, but this source can no longer be re-verified)

## gstack — sprint-workflow skills (complementary, not competing)
- **What:** Garry Tan's open-source (MIT) toolkit of ~23 slash-command skills that
  turn Claude Code into a virtual engineering team, orchestrating
  Think → Plan → Build → Review → Test → Ship → Reflect. Notable commands:
  `/office-hours`, `/plan-eng-review` (force assumptions out before coding),
  `/design-shotgun` (parallel UI directions), `/review` + `/codex` (multi-model
  independent audit), `/qa` (real Chrome via Playwright, not mocked),
  `/ship` / `/land-and-deploy`, `/cso` (OWASP + STRIDE threat modelling).
  Built on TypeScript, Bun, Playwright; works with Claude Code, Cursor, Codex.
- **Why it matters to CTO:** it is the *workflow* layer; CTO is the *economics*
  layer. They compose rather than compete — gstack decides what work happens,
  CTO decides what it should cost. Two concrete overlaps worth borrowing from:
  (1) its plan-review-before-build step is the strongest known defence against
  the single most expensive failure mode (building the wrong thing), which is
  exactly what `/token-coach:task` optimises for; (2) multi-model review
  (`/review` + `/codex`) is the same insight as routing verification to a
  cheaper independent model — our `critic` agent, generalised.
- **Cost caveat:** a 23-skill toolkit is 23 skill descriptions of always-on
  metadata (~40-60 tokens each, so roughly 1-1.5k tokens per session before any
  work). That is a reasonable trade for the workflow it buys, but it is exactly
  the kind of standing overhead `/token-coach:cto what's loaded` exists to surface — measure
  it rather than assume it.
- **Source:** https://github.com/garrytan/gstack (fetched 2026-08)

## Verify your own meter (the March 2026 caching incident)
- **Claim:** two bugs in Anthropic's prompt caching briefly caused 10-20x
  token inflation with no warning; users caught it only because they were
  measuring their own usage locally.
- **When:** always-on posture, not a technique: keep local measurement running
  (that is literally this plugin's report/history layer).
- **How:** watch the statusline cache % and /token-coach:cto spend cache-write
  numbers; a sudden read-share collapse or write spike WITHOUT a behavior
  change on your side is a platform anomaly — check status pages, file the
  report, don't assume it's you.
- **Source:** https://boringbot.substack.com/p/how-to-save-millions-in-claude-tokens (fetched 2026-07)
