---
description: Write a resume note before /clear — carry the state forward without carrying the context bill
argument-hint: "[optional focus for the note]"
allowed-tools: Write, Read, Bash(git status:*), Bash(git diff:*), Bash(date:*)
---

The user wants a handoff note so they can `/clear` (or start fresh) without losing the thread. Optional focus: **$ARGUMENTS**

This is the deliberate version of what auto-compaction does badly: *you* choose what survives, and it survives in a file rather than in a context window you keep paying to re-send.

## Write `HANDOFF.md` in the project root (or update it if present)

Use exactly this structure, filled from the conversation so far — no invented facts, and mark anything uncertain as uncertain:

```markdown
# Handoff — <task name> (<today's date>)

## Objective
<what we're trying to achieve, one or two sentences>

## Done so far
- <fact, with file paths — only things actually completed and verified>

## Current state
<where things stand right now: what works, what's half-finished, what's untested>

## Next steps
1. <the immediate next action, concrete enough to start cold>

## Key context
- <decisions made and WHY — the reasoning that would be expensive to re-derive>
- <constraints, gotchas, dead ends already ruled out (this is the highest-value section: it prevents repeating expensive mistakes)>

## Files that matter
- `path/to/file` — <why it matters>

## Open questions
- <anything unresolved that needs the user's input>
```

## Rules

- **Reference paths, don't paste code.** The next session can read files; it cannot recover your reasoning. Facts Claude can rediscover cheaply are worth less here than decisions it cannot.
- **Target 1-2k tokens.** Enough to restart cold, small enough that reading it is trivially cheap next session.
- If a `HANDOFF.md` already exists for a *different* task, ask before overwriting; if it's the same task, update it in place.
- Run `git status --short` (and `git diff --stat` if useful) to ground the "current state" section in what actually changed on disk.

## If the next session has a distinct role

When the next block of work is a different job (design vs SEO vs backend vs review), read `${CLAUDE_PLUGIN_ROOT}/skills/token-optimization/references/session-roles.md` and scope the note to that role: state what it should load, what it should deliberately *not* load, and hand forward only what that role consumes. A design session that never loads the database schema never pays for it.

## Close

Tell the user in two lines: the file path, and the exact next move — `/clear`, then open the new session with the ready-to-paste resume line. Give them the line filled in, not a template:

```
Read HANDOFF.md and continue as the <role> session.
Your scope: <one line>.
Already decided (do not re-open): <2-4 items>.
Ruled out (do not retry): <items + why>.
Deliverable: <what done looks like>.
```

The two clauses that earn their tokens are **"do not re-open"** (stops the new session re-litigating settled decisions — the most common multi-session waste) and **"ruled out + why"** (stops it repeating an expensive dead end, and that reasoning is exactly what cannot be cheaply rediscovered from the code).

Mention that resuming this way costs a ~1-2k-token read instead of inheriting an entire session's history on every turn — and that if the next task is *not* actually a different job, staying in the current session is cheaper than a cold start.
