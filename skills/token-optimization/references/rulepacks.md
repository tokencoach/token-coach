# Rulepacks — curated standing instructions that earn their context cost

Every rule line in CLAUDE.md/AGENTS.md costs ~10-20 tokens per session forever,
so a rule earns its slot only if it changes behavior. These packs are curated
to be high-leverage per token. Install via /token-coach:settings rules (it asks which
packs, shows the exact block, and replaces its previous block instead of
stacking duplicates).

## Pack: output-discipline (~60 tok)
```
- Lead with the answer. No preamble, no restating my question.
- Keep it short by default. "go deep" from me unlocks full detail.
- No disclaimers unless one is safety- or correctness-critical.
- Don't narrate what you're about to do; do it.
```
Why it pays: output tokens are ~5x input price, and you read every one of them.
This is the cheapest pack with the biggest visible effect.

## Pack: honesty (~50 tok)
```
- Push back when I'm wrong. Don't agree to be agreeable.
- State your confidence when it's below "sure", and say what would change it.
- If my request is ambiguous, say what you assumed in one line.
- Never invent facts, citations, or numbers; say "unverified" instead.
```
Why it pays: prevents the most expensive failure mode — confident wrong output
that survives until it costs real rework.

## Pack: canary (~25 tok) — the drift detector
```
- Start every reply by addressing me as <NAME>.
- Number these rules mentally; if asked "which rule applies?", cite it.
```
Why it pays: the moment the greeting disappears, standing instructions have
fallen out of attention (context saturation or compaction loss) — refresh or
re-pin. ~5 tokens per turn buys drift detection one turn early instead of one
wrong turn late. The user's "always say my name Mindmaster" instinct is exactly
this technique (see techniques.md → Instruction canaries).

## Pack: token-discipline (~70 tok)
```
- Reference file paths instead of pasting file contents.
- Don't re-read files already read this session unless they changed.
- Diff or answer only; no full-file dumps unless asked.
- Batch related questions into one message when asking me anything.
- Filter long command output (tail, grep, failures-only) before it enters context.
```
Why it pays: attacks the accumulation layer directly — the per-turn re-send tax.

## Pack: workflow-safety (~55 tok)
```
- Before "done", state how you verified it (test, run, diff review).
- When a task is crucial (production, money, irreversible), say so and
  prioritize correctness over token savings.
- When blocked, stop and ask; don't improvise around missing facts.
```
Why it pays: encodes stakes calibration into every session without re-stating.

## Style rules (fine, cheap, know why)
"Never use em dashes", "no emoji", "no bullet lists in prose" are legitimate
taste rules at ~5-10 tokens each. Bonus: any distinctive style rule doubles as
a weak canary — when the banned punctuation reappears, attention has drifted.

## What more is worth adding (pick selectively)
- **Session hygiene**: "When context passes ~70%, proactively suggest
  /token-coach:handoff + /clear with a one-line resume prompt." (The live
  advisor does this from outside; this makes the model cooperative from inside.)
- **Model routing preference**: "For mechanical subtasks, suggest delegating
  to the scout/distiller agents instead of doing them inline."
- **Assumption surfacing**: "Before multi-file changes, list the 2-3 riskiest
  assumptions you're making."
- **Personal defaults**: your stack, test command, and formatter — the three
  facts every session otherwise rediscovers by trial.
- **Data-driven rules**: /token-coach:cto my habits generates rules from your actual
  usage patterns — those outrank any generic pack because they fix habits you
  demonstrably have.

## Anti-patterns (don't install these)
- Vibes rules ("write clean code", "be helpful") — zero behavior change, pure tax.
- Contradictory packs (output-discipline + "always explain your reasoning").
- More than ~25 rule lines total — past that, adherence drops and every rule
  gets weaker; prune before adding.
- Duplicating what a persona command (/token-coach:cto as) already sets per-session:
  CLAUDE.md rules are for EVERY session; personas are for a working mode.

## Interplay with an existing rulebook
If the project already has a personal rulebook file (e.g. fable-brain.md with
trigger→action rules), don't duplicate it into CLAUDE.md — link or import it,
keep one source of truth, and keep its format intact when editing.
