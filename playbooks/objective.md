---
description: Plan the cheapest path to an objective — task classification, model choice, prompt rewrite, execution shape, budget
argument-hint: "<describe what you want to accomplish>"
allowed-tools: Bash(python3:*)
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate objective`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

The user wants to accomplish this objective with Claude:

<objective>
$ARGUMENTS
</objective>

## What CTO's knowledge graph selected for this objective (computed locally)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" resolve "$ARGUMENTS"`

The block above is the deterministic output of CTO's knowledge engine: the best-practice nodes most relevant to this objective (ranked by fit × what has actually worked for THIS user's measured history), any linked practices not yet covered, and the parts of a well-specified prompt that aren't yet evident. **Ground your plan in it** — the `RELEVANT` nodes are your source material (each carries a real Anthropic citation you should preserve), and the `TO SPECIFY` questions are exactly what section 3 must resolve. If a node surfaced because of the user's own data (a `your data:` reason), lead with that — personalized beats generic.

Load the token-coach:token-optimization skill (if not already loaded), then produce a **Token Plan** with these sections:

## 0. Stakes & binding constraint (elicit before optimizing)
Determine what's binding for THIS task — never assume "minimum tokens" is the goal:
- If the objective makes the stakes obvious (a one-off script vs "production payment flow"), state your read in one line and proceed: "Treating this as <throwaway|standard|crucial>; binding constraint <cost|quality|speed> — say otherwise and I'll re-plan."
- If ambiguous, ask ONE AskUserQuestion round with two questions: **Stakes** (Throwaway — quick and disposable · Standard · Crucial — correctness matters more than cost) and **Binding constraint** (Cheapest that works · Balanced · Best possible output · Fastest).
Then let the answer modulate everything below: **throwaway** → skip plan mode, memory, and ceremony; cheapest capable model; single turn. **Crucial** → do NOT pitch cheap models or trim rigor; add verification (critic agent / tests), plan mode, and durable notes; optimize only waste (bloat, re-reads, cold caches), never quality.

## 1. Task type
Classify: **deterministic** / **exploratory** / **mixed** — and say why. This drives everything else:
- **Deterministic** (refactor, rename, format conversion, boilerplate, config change, well-understood bug): output quality scales with *specification quality*, not model effort or token count. Spec tightly, use a cheaper model, verify mechanically. Paying for exploration here is waste.
- **Exploratory** (research, unknown-cause debugging, architecture, design, writing): more tokens genuinely buy quality. Do NOT starve it — budget generously — but structure it (plan mode, subagents, checkpoints) so exploration doesn't pollute the execution context.
- **Mixed**: split into an exploration phase and an execution phase, each with its own model and budget. The exploration output becomes the deterministic spec.

## 2. Model
The cheapest model that clears the quality bar (pricing and heuristics in the skill's references/model-selection.md). Name the model, the reason, and the escalation trigger: "if it fails twice on X, move up one tier — repeated cheap failures cost more than one expensive success."

## 3. Prompt
Work through the `TO SPECIFY` questions from the knowledge block above — those are the parts of a well-specified prompt (role/task, context, examples, constraints/output, success criteria) that CTO could not detect in the objective. If any are genuinely unknown and would change the plan, ask them in ONE AskUserQuestion round; otherwise fill them from what you can infer and say so. Then give the improved, fully-specified prompt in a code block, ready to paste.

## 4. Execution shape
Single turn vs plan mode vs subagents vs fresh session; what to provide up front vs let Claude discover; how to verify the result cheaply (test command, diff review, spot check).

## 5. Budget
Rough token/cost range for the recommended path, and the top 1-2 things most likely to blow it up (e.g. vague scope -> overbuilding; missing repro -> guess-and-check loops).

If the objective is too vague to classify, ask 2-3 targeted questions first (AskUserQuestion) instead of guessing. Keep the whole plan under ~40 lines — actionable beats exhaustive.
