---
description: Before one piece of work - what is worth doing at this size and what to skip, what to confirm before irreversible steps, what the prompt is missing, and which model
argument-hint: "<your goal, or the draft prompt you are about to send>"
allowed-tools: Bash(python3:*), Read
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate task`

If the line above starts with BLOCKED, relay it to the user verbatim and stop. Otherwise ignore it and continue.

<work>
$ARGUMENTS
</work>

## What CTO's knowledge graph selected (computed locally, stakes-gated)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" resolve "$ARGUMENTS"`

## The prompt check (RCTCO, stakes-gated)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" prompt-design "$ARGUMENTS"`

## Your task

Both blocks are deterministic and already gated on stakes: heavy techniques are
withheld from small tasks, and the prompt check only asks for the parts that
earn their place at this size. Trust them. Do not add techniques or prompt
parts of your own on top.

Answer as **CTO:** in this order, and skip any section that has nothing in it:

1. **Stakes, one line.** "Reading this as <throwaway|standard|crucial>; say
   otherwise and I'll re-check." If it is a throwaway and the task is clear,
   say "Nothing here is worth doing at this size. Just do it." and stop.
2. **Ask first.** Any `ASK BEFORE PROCEEDING` item: the question to settle
   before the irreversible step. This outranks everything else.
3. **Worth doing.** The relevant techniques, each as its fix in one line, with
   its citation kept. Lead with any that surfaced from the user's own data
   (a `your data:` reason).
4. **Skip.** What was withheld as not worth it at this size, in one line, so
   they know it was considered.
5. **Prompt.** If they gave a draft prompt and parts are missing: ask for those
   parts in ONE AskUserQuestion round if the answers would change the result;
   otherwise fill them from what you can infer, say so, and give the improved
   prompt in a code block ready to paste.
6. **Model.** The cheapest model that clears the bar, and when to move up a tier
   ("if it fails twice on X, go up one").

Keep it under 15 lines. For a full written plan (budget, execution shape,
phases), read `playbooks/objective.md` and follow it. For a prompt scorecard
with a predicted failure mode, `playbooks/prompt-check.md`. Only when they ask.
