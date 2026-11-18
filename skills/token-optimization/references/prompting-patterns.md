# Prompting Patterns — the cheapest token is the one that prevents a retry

A wasted turn costs the whole context re-send plus output plus your time.
Almost all wasted turns trace to underspecified prompts. Spec is free;
retries are not.

## The objective template

```
Goal: <one sentence — what "done" looks like>
Context: <what Claude CANNOT discover: exact error text, repro steps,
          relevant paths, decisions already made. NOT file contents on disk.>
Constraints: <stack, versions, style, what must not change>
Success criteria: <how the result will be verified — test command, behavior>
Output: <format & length — diff only / file / one-line answer / no explanation>
Non-goals: <what NOT to do — no refactors beyond X, don't touch Y>
```

Skip fields that don't apply — but "Success criteria" and "Non-goals" are the
two that prevent the expensive failure modes (confident-wrong loops and
overbuilding).

## Budgeting by task type (the black-box rule)

Token count is not the target — *fit* is. For **exploratory** work (research,
unknown bugs, design), more thinking/searching tokens genuinely buy quality:
give a generous budget, extended thinking, a capable model; don't cap it into
stupidity. For **deterministic** work, tokens beyond the spec buy nothing:
break the job into steps with checkable outputs, run them tight and cheap.
When a "simple" task keeps needing more tokens, that's a signal it was
actually exploratory (or under-specified) — reclassify instead of pushing.

## High-leverage habits

- **Plan mode for multi-file work.** A rejected plan costs hundreds of tokens;
  a wrong implementation costs tens of thousands (build + review + revert +
  redo, all accumulating in context). Approve the plan, then execution is
  deterministic — and can run on a cheaper model.
- **Batch related asks.** Three points in one message = one context re-send.
  Three separate messages = three re-sends of everything.
- **Front-load what you already know.** Every fact Claude must hunt for
  (which file, which env, how to run tests) is a tool-call round trip that
  stays in context forever. If you know it, say it.
- **Control output size.** Output ≈ 5x input price. "Answer in one line",
  "diff only", "no explanation unless something surprised you", "one-line
  summary per file" — routine phrases with 5x-priced savings. Never ask for
  essays you won't read.
- **Verification-first.** Tell Claude how to prove success ("run pytest
  tests/test_auth.py; done means green"). Converts "looks right" loops into
  one checked pass.
- **Interrupt early (Esc).** Wrong direction at 20% through a turn: stop and
  redirect. Letting a bad turn finish pays 5x output for content you'll
  discard AND leaves it polluting the context.
- **Ask for critique before generation on big deliverables.** "List questions/
  risks about this plan first" costs hundreds of tokens and routinely deletes
  a full wrong draft.

## Anti-patterns (name them when you see them)

- **Paste-dump**: pasting files/logs Claude can read or filter itself.
- **Scope-free asks**: "improve this" / "make it production ready" → model
  invents scope, you pay for it.
- **Vibes verification**: no success criteria → confident wrong answers
  survive until they're expensive.
- **Groundhog-day sessions**: re-explaining the project every session →
  belongs in CLAUDE.md/memory (pay once, not daily).
- **Premium-by-default**: Fable/Opus on mechanical work out of habit — see
  model-selection.md.
- **Starved research**: forcing exploratory work into a small model or tiny
  budget, then paying to un-wreck the confident wrong answer.
