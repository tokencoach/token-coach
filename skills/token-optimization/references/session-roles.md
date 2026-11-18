# Session roles and focused transfer

One giant session that does design, then SEO, then a database migration pays
the *union* of all three contexts on every turn of all three tasks. Splitting by
role means each session carries only what its own work needs — and the transfer
between them carries only what the next role actually consumes.

**When to split.** Not always: a small task in a warm session is cheaper than a
cold start (see caching.md — a fresh session re-writes the whole prefix at the
1.25-2x write premium). Split when *two of these* hold:
- the next task shares little context with the current one
- the current context is already past ~50% of the window
- the two tasks want different tools, skills, or MCP servers
- the work will span days and needs to be resumable independently

Otherwise stay put. "One session per task" is as wrong as "one session forever".

## Role cards

Each role gets its own instruction focus, tool surface, and — importantly — its
own *transfer contract* (what the next session actually needs from it).

| Role | Loads | Deliberately excludes | Hands forward |
|---|---|---|---|
| **Design / frontend** | design system, component conventions, screenshots | backend schema, deploy config, analytics | chosen direction (palette, type, layout), component names, what was rejected and why |
| **SEO / content** | site map, target keywords, existing copy, analytics | component internals, build config | page-level decisions, keyword→URL map, copy that's approved |
| **Backend / data** | schema, migrations, API contracts | design tokens, marketing copy | schema changes made, contracts altered, migration state |
| **Research / spike** | sources, findings, open questions | the whole codebase | the *conclusion* and the ruled-out branches, not the search transcript |
| **Review / QA** | the diff, tests, acceptance criteria | design rationale, planning history | ranked findings only |
| **Ops / release** | deploy runbook, env config, CI status | design, research | what shipped, what to watch, rollback path |

The exclusion column is the one that saves money. A design session that never
loads the database schema never pays for it.

## Focused transfer — role-to-role, not everything-to-everything

Generic handoff notes get read once and re-derived anyway. A *targeted* one
states what the receiving role needs and nothing else:

```
Read HANDOFF.md and continue as the <ROLE> session.
Your scope: <one line>.
Already decided (do not re-open): <2-4 items>.
Ruled out (do not retry): <items + why>.
Deliverable: <what "done" looks like>.
Out of scope: <what the previous session owned>.
```

Two clauses do the heavy lifting. **"Do not re-open"** stops the new session
re-litigating settled decisions — the single most common waste in multi-session
work. **"Ruled out + why"** prevents repeating an expensive dead end, and that
reasoning is the part that cannot be cheaply rediscovered from the code.

`/token-coach:handoff` writes the note; add the role and these two clauses when
the next session has a distinct job.

## Tool surface per role

Every enabled MCP server's tool definitions sit in context permanently, whether
used or not (see memory-architecture.md). Role-scoping is therefore a direct
saving, not just tidiness:

- Enable an MCP server in the project where its role lives, not globally.
- Skills are cheaper — name + description only until triggered — so a broad
  skill library costs little; a broad MCP surface costs every turn.
- Prefer a skill over an MCP server when the capability is knowledge rather
  than a live integration.
- Before adding either, ask what it replaces. Additive setups only grow.

## Choosing skills and MCP servers for a task

The selection rule that saves the most: **load capability for the work you are
actually doing now, not for the work you might do.**

1. Name the deliverable.
2. List what the model cannot do unaided (live data, external writes, file
   formats, browser control) — those are candidate MCP servers or tools.
3. List what it could do better with a procedure (formats, checklists,
   house style) — those are candidate skills.
4. Everything else: the model already knows it. Adding instruction for it is
   the pattern modernize.md exists to delete.
5. After the task, disable what you enabled for it if it does not serve the
   project's standing role.
