# Model Selection — right tier per task

Pricing ($/MTok input/output): Fable 5 $10/$50 · Opus 4.8/4.7/4.6 $5/$25 ·
Sonnet 5/4.6 $3/$15 · Haiku 4.5 $1/$5. Output ≈ 5x input on every tier.
Same task on Haiku vs Fable differs ~10x on input, ~10x on output.

## Heuristics by task type

**Haiku 4.5 ($1/$5)** — deterministic and mechanical work:
- renames, format conversions, boilerplate, simple CRUD, config edits
- commit messages, changelogs, short summaries of short inputs
- classification, extraction, log filtering
- subagent grunt work (file scanning, list building)
Rule: if you could write step-by-step instructions a junior dev couldn't get
wrong, Haiku is enough — the spec does the work, not the model.

**Sonnet 5 / 4.6 ($3/$15)** — the default workhorse:
- day-to-day feature work, most debugging with a repro, refactors, tests
- code review of ordinary changes, docs, data analysis
Rule: default here; move only with a reason in either direction.

**Opus 4.8 ($5/$25)** — hard, long-horizon, ambiguous:
- architecture and design decisions, gnarly multi-file changes
- unknown-cause debugging, long autonomous agentic runs
- high-stakes writing and review

**Fable 5 ($10/$50)** — the hardest problems only:
- work Opus demonstrably struggles with; deepest research; longest autonomous
  runs. At 2x Opus and 10x Haiku, casual use of Fable for routine tasks is the
  single most expensive habit visible in usage reports.

## Escalation / de-escalation rules

- **Escalate after 2 failed attempts.** Two cheap failures + a third attempt
  usually costs more than one first-try success on the higher tier — and fills
  context with failed-attempt noise that degrades the retry. Escalate on
  *capability* failures (misunderstands, wrong approach), not *spec* failures
  (you were vague — fix the prompt first, that's free).
- **De-escalate the execution phase.** After planning/exploration on a big
  model produced a tight spec, execution of that spec is deterministic —
  a smaller model can carry it out.
- **Don't de-escalate verification of critical work.** Review of subtle logic
  by a model dumber than the author is theater.

## Switching mechanics in Claude Code

- `/model` switches the conversation model (also mid-session).
- **Plan-on-big, execute-on-small**: use the plan-mode model split (e.g.
  Opus/Fable for plan mode, Sonnet for execution) where offered by /model.
- **Subagents pin their own model** — agent definitions accept a `model` field;
  send exploration to cheap subagents while the main thread stays capable.
- **Effort levels** (Opus 4.7+/Fable): lower effort = fewer tool calls, terser
  output. High effort on routine work burns tokens on deliberation; on hard
  work it's the point. Fast mode (Opus) trades premium price for speed — it is
  not a quality lever.

## The hidden cost of switching

Prompt caches are per-model. Switching models mid-session means the next turn
re-writes the entire context as a cache write (1.25-2x input price) on the new
model. On a 200k-token context at Sonnet rates that's ~$0.75-1.20 for the
switch itself. Switch at natural boundaries (task done, post-/clear, post-
compact), not mid-task — or contain the other model in a subagent, which
leaves the main thread's cache intact.
