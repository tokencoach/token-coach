---
description: Teach token-coach a new technique — distill a paper, blog post, or docs page into the plugin's knowledge library
argument-hint: "<url or topic to learn>"
allowed-tools: Bash(python3:*), WebFetch, WebSearch, Read, Edit, Write
---
!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate learn`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

The user wants token-coach to learn from: **$ARGUMENTS**

This is the plugin's continuous-learning loop: outside knowledge (research papers, Anthropic docs, community techniques) gets distilled into the local library so future sessions apply it automatically.

## Procedure

1. **Fetch** — if a URL was given, WebFetch it. If a topic, WebSearch first, pick the 1-2 most authoritative sources (prefer: Anthropic docs > papers > established engineering blogs), then fetch. If nothing credible is found, say so and stop — do not invent a technique.
2. **Distill into a technique card** using exactly this format:

```
## <Technique name>
- **Claim:** <what it improves, with numbers if the source gives them — mark estimates as estimates>
- **When:** <task types where it applies; when NOT to use it>
- **How:** <2-5 concrete steps or a minimal example>
- **Cost math:** <effect on input/output/cache tokens, sanity-checked against real pricing: output ≈ 5x input; cache reads 0.1x>
- **Source:** <url> (fetched <date>)
```

3. **Verify before saving** — check the card's cost claims against the pricing in the token-optimization skill. If the source's numbers conflict with current pricing or seem promotional, keep the technique but flag the numbers ("source claims X; unverified").
4. **Save** — append the card to `${CLAUDE_PLUGIN_ROOT}/skills/token-optimization/references/learned.md` (create the file with a `# Learned techniques` header if missing). Show the user the final card and where it was saved.
5. If the technique deserves promotion into a core reference file (it's fundamental, verified, and broadly applicable), say so and offer to merge it there instead.
6. **Register it in the knowledge graph** so CTO surfaces it automatically in `/token-coach:task` and `/token-coach:task`. Only do this when the technique is a genuine, actionable best-practice (not a one-off trick). Build a compact node and pass it as one JSON argument:

    ```
    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/knowledge.py" add-node '{"id":"short-kebab-id","domain":"prompting|context|model|caching|tools|memory|workflow|verification","title":"...","summary":"one or two sentences","fix":"the concrete do-this action","source":{"title":"...","url":"..."},"triggers":{"keywords":["..."],"intent":["cost|context|which-model|plan-task|prompt-quality|tools|memory|recurring|verification|workflow"]},"related":["existing-node-id"]}'
    ```

    Pick the closest `domain`, give 2-4 real `keywords` from the technique, and cite the same source as the card. This writes to the user's LOCAL overlay only (`~/.claude/token-coach/knowledge_local.json`) — the shipped corpus is never modified. Confirm to the user that CTO will now surface it when relevant.

Keep the whole interaction under ~30 lines of output. One card per invocation.

## Applicability is required, not optional

When registering the technique with `knowledge.py add-node`, you must supply
`effort` (trivial/small/medium/large), `min_stakes` (throwaway/standard/crucial)
and `skip_when` (one sentence: when NOT to do this). `add-node` refuses the blob
without them.

This is not bureaucracy. A node without those fields cannot be gated, so the
resolver would surface it for every matching topic at every task size &mdash;
including the throwaway ones where the honest answer is "just do the task".
If you cannot say when a technique should be skipped, you do not yet understand
it well enough to teach it to the graph.
