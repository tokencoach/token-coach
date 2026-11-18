---
description: Design a task - turn one goal into a right-sized system of agents, skills, tools and schedules, checked for cost and safety, then scaffold it
argument-hint: "<the goal, e.g. a content strategist for my product on Instagram, X and Threads>"
allowed-tools: Bash(python3:*), Read, Write
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate design`

If the line above starts with BLOCKED, relay it to the user verbatim and stop. Otherwise ignore it and continue.

<goal>
$ARGUMENTS
</goal>

## The spec format

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/design.py" schema`

## Your task

You are designing a system the user will own and run with Claude Code's own
parts: subagents (`.claude/agents/`), skills (`.claude/skills/`), scheduled
tasks or cloud routines, and MCP connectors. CTO runs none of it. Answer as
**CTO:**.

1. **One question, only if it changes the design.** If the goal leaves open
   which platforms or accounts, or whether anything may act without a person
   approving it, ask that one question with the options and stop. The default
   for anything outward-facing is: drafts only, a person approves.
2. **Draft the spec** and write it to `design/spec.json` in the current
   directory. Drafting rules:
   - One agent per job that needs different tools, a different cadence, or
     would flood another's context. Platform craft (hooks for X, reel scripts
     for Instagram) goes in **skills**, not extra agents.
   - Strategy lives in shared files one agent owns (a brief, a calendar, a
     performance note); agents never talk to each other live.
   - Exploratory work (research, what is working) on a capable model, weekly.
     Repeatable drafting from a plan on `claude-sonnet-5-5` at medium effort.
   - Every post, send, reply, email or purchase is an action with
     `"outward": true, "approval": "human"`, writing to `queue/<platform>/`.
   - Official platform APIs only; mark every non-Anthropic tool
     `"first_party": false`. Anything reading local transcripts or keys runs
     `"where": "local"`.
3. **Check it:** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/design.py" check design/spec.json`.
   Fix every `approval` and `privacy` finding, and every `model`, `merge` or
   `cadence` finding unless the user's goal clearly needs it (say why). At
   most two revisions; then present what remains.
4. **Present**, in this order:
   - The system as a table: agent, job, model and effort, cadence, skills, tools.
   - **What changed from the ask, and why**, one line each, citing the
     finding (for example "X and Threads drafting merged into one agent with
     two skills: same tools, same cadence").
   - The cost block from the check, with its Assumption line kept.
   - **Roll out in order**: the one agent whose output they would miss most
     first, two weeks, then the next.
   - **Before connecting anything**: each third-party tool to vet, and that
     posting stays with them.
5. **Offer to scaffold:** "Scaffold it into `design/`?" On yes:
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/design.py" scaffold design/spec.json design`.
   It never overwrites a file. Then list the next steps: fill each skill
   (the skill-creator skill helps), fill and run each eval case with
   `claude plugin eval` against the no-skill baseline, schedule each agent as
   SCHEDULE.md says, and vet each connector before adding it.
