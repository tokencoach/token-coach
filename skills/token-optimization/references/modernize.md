# Modernizing setup for newer models — delete what stopped earning

**The correction that matters:** newer models follow instructions more closely,
so scaffolding written for older ones stops *helping*. It does not stop
*costing*. Those tokens are still sent in the prefix and still billed on every
turn of every session. The model will not trim them for you — trimming is a
maintenance job, and it is the highest-yield one available because the savings
recur forever.

Second effect, worse than the cost: instructions written to overcome an older
model's reluctance now **overtrigger**. "CRITICAL: you MUST use the search tool"
made a 2024 model search sometimes; on a current model it searches constantly.
Stale scaffolding actively degrades output while charging rent.

## Deletion catalog

Ordered by how often it appears in real setups. Token estimates are per session,
recurring.

| Pattern to find | Why it stopped earning | Action |
|---|---|---|
| `CRITICAL:` / `YOU MUST` / `ALWAYS` on tool use | Written to beat old reluctance; now causes overtriggering | Soften to "Use X when…" (~15-40 tok) |
| "If in doubt, use [tool]" | Same; the default is already correct | Delete (~10 tok) |
| "Default to using [tool]" | Same | Replace with a trigger condition (~15 tok) |
| "After every N tool calls, summarize progress" | Current models give good interim updates unprompted | Delete, then re-baseline (~25 tok) |
| "Double-check / verify before returning" on knowledge work | Self-verification is now default behaviour | Delete, re-baseline (~20 tok) |
| Long anti-"AI slop" design preambles | A one-line nudge now achieves what a paragraph used to | Compress to one line (~100-300 tok) |
| Explanations of things the model knows (what REST is, what pytest does) | Never earned anything; pure prefix weight | Delete (~50-500 tok) |
| Tool descriptions restated in CLAUDE.md | Already in the tool schema; you pay twice | Delete (~30-100 tok) |
| `budget_tokens` plumbing / thinking-budget prose | Removed on current models; adaptive thinking replaces it | Delete, use effort (~20 tok) |
| Prefill workarounds ("start your reply with {") | Prefill is unsupported on current models | Use structured outputs (~15 tok) |
| Politeness and role padding ("You are a helpful expert…") | Contributes nothing measurable | Cut to the specific role only (~20-60 tok) |
| Duplicated rules across CLAUDE.md and AGENTS.md | Paid twice, and they drift | Symlink one to the other |

## What to KEEP — deleting these costs more than they save

- Project facts the model cannot infer: stack, versions, test command, deploy
  path, directory conventions.
- Constraints and non-goals: "never touch `legacy/`", "no new dependencies".
- Genuine decisions and preferences: tabs vs spaces, error-handling policy.
- Anything that has demonstrably changed behaviour when present.

The test: **would a competent new teammate need to be told this?** If yes, keep
it. If it is something the model already knows, or something it now does by
default, delete it.

## Method — measure, don't guess

1. Baseline: run `/token-coach:cto what's loaded` and record Tier-1 token count.
2. Delete a block. Do not rewrite it more cleverly; deletion is the experiment.
3. Run the same 2-3 representative tasks and compare output quality.
4. If quality holds, the block was rent. If it drops, restore *only the
   sentence that mattered* — usually far shorter than the original.
5. Re-run `/token-coach:cto what's loaded`; the delta is a recurring per-session saving.

Do this once per model generation. A prompt tuned for a model two generations
back is almost always paying for behaviour that is now free.
