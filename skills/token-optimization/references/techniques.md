# Technique Cards — named, verified, with cost math

Community + research techniques, verified against sources (fetched 2026-07).
Numbers from third-party benchmarks vary by workload — treat as directional;
`/token-coach:cto learn <url>` adds new cards to references/learned.md.

## Caveman (terse-output style)
- **Claim:** force compressed, telegraphic responses — no niceties, no filler.
  Viral claims of 60-75% savings; independent benchmarks measured **14-21%
  output-token savings** (JetBrains measured ~8.5%), rising to **~39% total
  session cost** once prompt caching multiplies across turns.
- **When:** interactive chat where you read answers once; agent pipelines with
  verbose intermediate output. NOT for deliverables (docs, explanations you'll
  reuse) or teaching moments.
- **How:** add to prompt/CLAUDE.md: "Respond in compressed telegraphic style:
  core meaning only, no politeness, no preamble, no recap. Expand only on
  explicit request." Never caveman the *spec you send* — compressing success
  criteria and constraints causes retries that cost more than the words saved.
- **Cost math:** output ≈ 5x input price, so output-side compression is the
  highest-leverage verbosity lever.

## Ponytail (minimum-viable-change discipline)
- **Claim:** "laziest senior dev" framing — before writing code, check if the
  task is solved by deleting code, reusing existing code, stdlib, or a
  platform feature; make the smallest reasonable change. Author benchmarks:
  ~54% less code, ~20% cheaper, ~27% faster; independent reviewers dispute
  the benchmark methodology, but the anti-overengineering direction is sound.
- **When:** any coding agent work; strongest on mature codebases where
  runaway refactors are the failure mode. NOT when the task genuinely needs
  new architecture.
- **How:** instruct: "Do the minimum viable change. Before writing code ask:
  can this be solved by deleting, reusing, stdlib, or config? No refactors,
  helpers, or abstractions beyond the ask. Prefer editing over regenerating."
- **Cost math:** less generated code = fewer 5x-priced output tokens AND a
  smaller diff to review/fix later — savings compound into future turns.

## Graphify / LLM Wiki (knowledge layer instead of re-reading)
- **Claim:** from Karpathy's LLM-wiki pattern. Build a persistent, queryable
  knowledge representation of a codebase/doc-set once (Graphify: AST pass +
  parallel subagents -> knowledge graph; LLM Wiki: incrementally maintained
  interlinked wiki) instead of re-exploring raw sources every session.
- **When:** repos/doc-sets you interrogate repeatedly across sessions; team
  onboarding; research corpora. NOT worth the build cost for one-off tasks.
- **How (plugin-native approximation):** have the distiller/scout agents
  produce per-module digest files (ARCHITECTURE.md, module summaries) once;
  point CLAUDE.md at them; refresh on big changes. Full tools: Graphify,
  LLM Wiki (see sources in learned.md when imported via /token-coach:cto learn).
- **Cost math:** pay exploration once (cheap models can do it), then every
  future session reads a 2k-token digest instead of 50k tokens of raw source.

## Format selection: TOON vs JSON vs Markdown vs CSV
- **Claim:** serialization choice changes input-token count materially for the
  same data. TOON (Token-Oriented Object Notation) declares fields once and
  streams rows — typically ~40-60% fewer tokens than pretty-printed JSON on
  uniform arrays of objects.
- **When:** feeding structured data IN. Uniform records -> TOON or CSV;
  nested/irregular -> minified JSON (single line, no pretty-print); small
  human-checked tables -> Markdown; huge flat data -> CSV, or better, let
  Claude query it with code instead of ingesting it.
- **How:** TOON shape: `users[2]{id,name,plan}: 1,alex,max 2,asha,pro`
  vs the same as pretty JSON at ~3x the tokens. Also: strip fields the task
  doesn't need before sending — the cheapest field is the one not sent.
- **Cost math:** measure, don't guess — token counts differ by tokenizer;
  spot-check with a token counter on a sample before committing a pipeline.

## PDF -> text extraction
- **Claim:** attaching a PDF processes pages as images+text (thousands of
  tokens per page); extracting the text first costs hundreds per page.
- **When:** text-dominant PDFs (papers, reports, contracts). Keep the PDF
  path only when layout/figures/scans carry the meaning (then send only the
  pages that matter).
- **How:** `pdftotext file.pdf -` (or the pdf skill) -> paste/pipe the text,
  ideally through the distiller agent first. For mixed docs: extract text
  globally + attach the 2-3 figure pages individually.
- **Cost math:** a 30-page PDF as attachment can cost 50k+ tokens; extracted
  and distilled, often under 5k for the same decisions.

## Instruction canaries ("take names")
- **Claim:** cheap drift detector. Pin a tiny mandatory behavior (e.g. "start
  every reply with ⚑" or "address me by name first"); the moment it disappears,
  the model has stopped attending to your standing instructions — context is
  saturated or instructions got compacted away.
- **When:** long sessions, heavy-context work, post-compaction. 
- **How:** put the canary rule in CLAUDE.md (it sits at the front of context).
  On a missed canary: don't argue — /compact or /clear and re-pin, or restate
  the critical instructions. Bonus variant: number your rules and require the
  model to cite the rule number when a rule applies.
- **Cost math:** ~5 tokens per turn buys early detection; catching drift one
  turn late typically costs a full wrong turn (context re-send + 5x output).

## Agentic loop hygiene (stop re-reading the world)
- **Claim:** the classic waste loop is an agent re-reading unchanged files or
  re-listing directories every iteration — each pass re-enters context and is
  re-sent every subsequent turn.
- **How:** (1) read a file once; afterwards reference it — it's already in
  context. (2) Maintain a running STATE note (files touched, decisions,
  next step) instead of re-deriving. (3) Prefer targeted edits over
  regenerating whole files (regeneration = 5x-priced output). (4) Batch
  independent tool calls in one turn. (5) Keep the cache prefix stable
  mid-loop: no model switches, no MCP toggles, no CLAUDE.md edits.
- **Cost math:** a 5k-token file re-read on turn 10 of 50 costs its size once
  plus re-sends in all 40 remaining turns — ~200k cumulative prompt tokens
  for zero new information.

## Refresh triggers (when to /clear vs /compact vs continue)
| Signal | Action |
|---|---|
| New objective, no carryover needed | /clear (or new session) |
| Milestone done, history = noise, task continues | /compact with a focus hint |
| Context > ~60-70% of window mid-task | /compact at the next natural checkpoint (before auto-compact picks the moment for you) |
| Model ignoring instructions / canary missed | re-pin instructions; if it persists, /compact or /clear |
| Same task, stepping away briefly | keep the session (resume beats restart — cache) |
