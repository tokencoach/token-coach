# Prompt Caching — the 90% discount you can lose without noticing

Claude Code caches automatically; your job is to not break it. Mechanics:

- **Prefix match.** The cache covers the rendered prompt from byte 0. Any
  change early in the prefix (tools, system prompt, CLAUDE.md) invalidates
  everything after it.
- **Pricing:** reads 0.1x input price · writes 1.25x (5-min TTL) or 2x
  (1-hour TTL). Break-even: 5m TTL pays for itself on the 2nd request; 1h TTL
  needs ~3 reads.
- **TTL refreshes on use.** Every message within the TTL keeps the cache
  alive. A gap longer than the TTL = the entire context is re-written at the
  write premium on your next message.

## What a cold start actually costs

Context 150k tokens on Sonnet ($3/MTok): warm turn ≈ $0.045 prompt cost;
cold turn ≈ $0.56 (5m TTL) / $0.90 (1h TTL). On Fable ($10/MTok): warm ≈
$0.15, cold ≈ $1.88-3.00. One coffee break past the TTL on a fat context is
a real-money event — this is why `/token-coach:cto spend`'s "cache read share"
number matters (healthy ≥70%).

## Invalidators (what silently re-writes your whole cache)

- **Model switch** — caches are per-model; the new model writes from scratch.
- **Tool/MCP changes mid-session** — tools render at the very front of the
  prompt; enabling/disabling a server invalidates everything.
- **Editing CLAUDE.md (or hooks/settings that inject into the prompt) mid-
  session** — front-of-prompt content; edit between sessions, not during.
- **/compact and auto-compact** — rewrite history; next turn is a full write.
  Necessary sometimes, just don't do it rapid-fire.

## Cache-friendly habits

1. **Batch your work in bursts.** Rapid iteration inside the TTL rides the
   0.1x rate; drip-feeding one message per 20 minutes pays the write premium
   every single time.
2. **Don't restart sessions without a reason.** A fresh session on the same
   task re-writes everything the old session had cached. Restart to CHANGE
   task (then it's a win); resume/continue to keep working the same one.
3. **Front-load config, then leave it alone.** Set model, MCP servers, and
   CLAUDE.md before starting work; change them at task boundaries.
4. **Big context + short TTL gap coming up?** Finish the thought before
   stepping away, or accept the re-write; on huge contexts consider /compact
   at the natural checkpoint so the eventual re-write is of a smaller prefix.

## Reading your numbers

In `/token-coach:cto spend`: *reads* are the discounted tokens (0.1x); *writes
5m/1h* are the premium tokens (1.25x/2x); *uncached* input is full price.
Read share = reads / total prompt tokens. Low share with many sessions per
day = restart habit; low share with few long sessions = gaps past the TTL.

## What loses the cache mid-session (Claude Code, checked 14 Nov 2026)

Source: https://code.claude.com/docs/en/prompt-caching

The cache matches from the start of the request, so one change near the top
reprocesses everything after it.

**Loses it:** switching model (each model has its own cache; `opusplan`
switches on every plan-mode toggle; a skill whose frontmatter names another
model switches for that turn); turning fast mode on or off; changing effort on
older models (kept on Fable 5.1 and later, Opus 5.5, Sonnet 5.5 and Haiku 5.5
with an API key or a plan); connecting an MCP server or denying a whole tool
when tool search is off; `/compact` (by design); dropping a batch of old
images; the first session after a Claude Code upgrade.

**Keeps it:** editing files; editing CLAUDE.md (the edit does not apply until
`/clear`, `/compact` or a restart); changing permission mode; changing output
style; invoking a skill or command; `/recap`; `/rewind`; spawning a subagent.

**Lifetime:** the main conversation gets one hour on a plan within its included
usage, and five minutes on usage credits, an API key or a cloud provider.
Subagents, compaction and other side requests get five minutes. `promptCacheTtl`
and `subagentPromptCacheTtl` (`5m` or `1h`, Claude Code 2.1.242 or later) set it
yourself. A one-hour cache charges more for writes.

**Compacting cold costs the most:** with no cache left to read, the summary
request reprocesses the whole history. Compact at a natural break while the
cache is warm, or hand off and `/clear`.

**See it:** `/usage` has a `Prompt cache (main)` line with the hit ratio,
misses and likely cause of the last miss. `/token-coach:cto cache` gives the
same across every session of the last 30 days, by cause, with the cost.
