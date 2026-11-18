---
description: Are you on the right Claude plan? Keep, downgrade or switch, from your own usage and your peak 5-hour burst, including when the honest answer is to pay less
argument-hint: "[what you pay per month, e.g. 100 | api]"
allowed-tools: Bash(python3:*)
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate plan`

If the line above starts with BLOCKED, relay it to the user verbatim and stop. Otherwise ignore it and continue.

## CTO's plan check (computed locally from this machine's history)

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan_advisor.py" --from-text "$ARGUMENTS"`

## Your task

Relay the verdict as **CTO:** in at most 4 lines, **verbatim in substance**,
including when it says to downgrade, to stop paying for a plan, or that nothing
needs changing. Never soften a downgrade: saying the unprofitable thing when it
is true is the reason anyone believes the rest of CTO's numbers.

- If it says "Tell CTO what you pay" but their words above already say what they
  pay (a `$` in their text can get lost on the way to the script), run
  `plan_advisor.py --pay <number>` or `--api` yourself with the same path. If
  they have not said, ask what they pay per month, or whether they pay per
  token on the API, in one question, then run it the same way.
- Always keep the peak 5-hour figure in the answer: plan limits bind on that
  window, not the monthly total.
- Do not name a plan tier the output did not name.
- If their words include **share** (or they ask for a card or an image), run
  `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan_card.py" --from-text "<their words>"`
  and give them the path it prints: opening it saves a PNG. Mention that the
  card holds only the verdict and the two numbers, and that nothing was uploaded.

