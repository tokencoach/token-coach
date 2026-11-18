---
description: Critique a prompt before spending tokens on it — spec completeness, likely failure mode, improved rewrite, right model
argument-hint: "<paste the prompt you intend to send>"
allowed-tools: Bash(python3:*)
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate prompt-check`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

The user intends to send this prompt to Claude and wants it checked BEFORE spending tokens executing it:

<prompt-draft>
$ARGUMENTS
</prompt-draft>

## CTO's deterministic 5-part check (computed locally)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" prompt-design "$ARGUMENTS"`

The block above is CTO's mechanical scan of the five parts of a well-specified prompt. Treat it as the backbone of the scorecard below — the parts it marked missing are where your critique should concentrate; don't contradict a `✓` without a concrete reason. (It's a heuristic: if it flagged a part you can see is actually present, note that and move on.)

Load the token-coach:token-optimization skill if needed, then evaluate:

## 0. Stakes are already calibrated — don't re-litigate them

The script above now does this deterministically, for zero model tokens: it
infers stakes from the prompt text and only requires the parts that earn their
ceremony at that level. `task` is required at every level; role, context,
constraint, output and success criteria from `standard` up; examples only at
`crucial`.

So **trust its header**. If it says *"read as a throwaway ask"* and the task is
clear, relay "fine as-is, send it" in one line and stop — do not produce a
scorecard it deliberately withheld. If it asks for specific parts, those are the
ones that matter; do not add parts of your own on top.

Override it only when you can see something the text could not show — the user
said this was for production, or you know the run is expensive. Then re-run with
`--stakes crucial` rather than arguing with the output.

## 1. Spec scorecard (one line each, PASS/FAIL + reason)
- **Objective clarity** — is "done" unambiguous?
- **Success criteria** — can the result be verified? By what?
- **Context economy** — does it include what Claude *cannot* discover (paths, exact error text, repro steps, constraints) and *omit* what Claude can read itself (never paste whole files that are on disk)?
- **Output shape** — format and length stated? (output tokens cost ~5x input price)
- **Scope bounds** — non-goals stated? Unbounded scope -> overbuilding, the biggest silent cost.

## 2. Predicted failure mode
The single most likely way a model wastes turns on this prompt as written (wrong assumption it will make, thing it will overbuild, question it will have to ask).

## 3. Rewrite
The improved prompt in a code block, ready to paste. Preserve the user's intent; add only what changes the outcome.

## 4. Model + mode
Which model to run it on and whether plan mode / extended thinking is worth it — one line of justification each.

Be direct. If the prompt is already good, say so in two lines and stop — do not pad.
