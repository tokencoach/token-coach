<p align="center">
  <img src="assets/mascot/motion/webp/01-idle-breathing.webp" width="260" alt="CTO's platypus, calm, eyes closed: nothing to say">
</p>

<h1 align="center">CTO</h1>
<p align="center"><strong>Know what's worth doing.</strong><br>
A token coach for Claude Code</p>


**CTO tells you which Claude Code techniques are worth it for the task in front
of you and which to skip, tells you when you are on the wrong plan (including
when to pay less), and grades its own advice in dollars, saying plainly when it
has not paid off.**

A plugin for Claude Code. It reads the usage Claude Code already writes to your
disk, speaks up only when something is worth it, and counts its own cost
against its own savings.

## Where it stands (read this first)

- **It does not claim to pay for itself yet.** That pitch waits until the
  tracker records at least one real saving on real usage. As of 4 Oct 2026,
  on the maintainer's machine, CTO has made 31 recommendations and none is
  proven to have saved money, because that usage leaves little to save (its own
  qualifier still calls it MARGINAL). CTO says the same thing itself: ask it
  "did it pay off" and it answers that nothing has measurably paid off, so
  "don't pay for it on this evidence". When a saving is proven,
  `/token-coach:cto receipt` shows it.
- **Task matching is tested on our own phrasing, not yet on yours.** It picks
  the right technique for 45 of 45 tuned test cases. On paraphrases it was not
  tuned on it scores 10 of 10 on one set and 21 of 22 on a second (14 Nov
  2026, up from 4 of 10). The maintainer wrote those paraphrases too, so
  expect a lower score on your own wording. When unsure it says nothing rather
  than guessing, so it misses more than it misleads. On 1,068 real prompts it
  spoke up about a described problem 4 times. All numbers are reported by
  `cto dev eval`.
- **Its own cost is small and measured:** $0.02 over the last 30 days, while
  measuring $1,966 of usage on the maintainer's machine (4 Oct 2026).

Everything described below as working, works today. Everything not built yet
is in [What is coming](#what-is-coming-not-built-yet), labelled as such.

## What it adds to Claude Code's own `/usage` and `/insights`

Anthropic's `/usage` and `/insights` show what you spent and suggest general
improvements. They are good; use them. CTO adds six things they do not:

1. **Applicability.** For the task in front of you, which techniques are worth
   doing at its size, and which are not. On a quick task the honest answer is
   often "nothing, just do it", and CTO says that.
2. **Advice to pay less.** It compares what you consume, and your heaviest
   5-hour window, against what you pay, and will tell you to downgrade.
3. **Graded outcomes.** Every recommendation is checked afterwards against your
   own later sessions and counted only if the numbers moved beyond noise.
4. **A pause before irreversible steps.** On a high-stakes prompt that drops,
   deletes, deploys or bills, Claude asks you where to approve before it runs,
   and says so when the session is in a mode where nothing else would ask.
5. **Your cache history, by cause.** `/usage` shows the cache for the session
   you are in. `/token-coach:cto cache` reads every session of the last 30
   days: how often the cache was lost, whether a break, a model switch or
   something else lost it, what that cost, which cache lifetime you really
   get, and the one change that would have avoided the most. The status line
   counts down to when the cache expires and shows what going cold would
   re-read.
6. **What your permission rules add up to.** `/permissions` lists the rules.
   `/token-coach:cto permissions` says what Claude Code may do here without
   asking, and which rules are wider than they look (a wildcard on an
   interpreter, a hard-to-undo command on allow, a readable `.env`). It only
   reads; you change rules with `/permissions`.

## It runs on its own

No setup. Once installed, CTO measures each session when it ends and speaks up
only when something is worth it, at most a few times a session:

| When | What CTO does |
|---|---|
| a high-stakes prompt contains an irreversible step | Claude asks you where to approve, before that step runs |
| context passes 50, 70 or 85% | one line with the fix (delegate, `/compact`, or hand off and `/clear`) |
| a big prompt misses the cache | the fix: resume instead of restarting, and the cache lifetime you actually have |
| you resume a big session whose cache has expired | one line to you (not to Claude, so it costs no tokens) before you type: carry on, or `/clear` and start from a note |
| a high-stakes prompt lacks success criteria or constraints | up to two questions before starting |
| a technique clearly fits the task | one line with the fix; silent on small tasks |
| the first session of each week | what moved and why, in two lines (and by email, if you set that up) |
| the same task shape recurs across sessions | suggests turning it into a skill |
| a repo has room on a measurable metric, and nothing is running | offers one two-week experiment there; on yes, compares the repo's own sessions before and after and reports it kept or set down |
| every session ends | logs it, grades earlier advice, and learns which advice works for you, per repo; advice that keeps making no difference is set aside for 60 days (`/token-coach:cto what have you learned`) |

`/token-coach:settings quiet` keeps only the irreversible-step pause and the
two money alerts. `off` silences it while measurement carries on.

## Five commands

| Command | For |
|---|---|
| `/token-coach:cto [question]` | How am I doing? Or ask anything in plain words: "where did the money go", "did it pay off", "what's loaded", "my habits", "trends", "receipt", "cache", "permissions" |
| `/token-coach:task <goal or draft prompt>` | Before a piece of work: what is worth doing, what to skip, what to confirm, what the prompt is missing, which model |
| `/token-coach:design <goal>` | Design a task: one goal into a right-sized system of agents, skills, tools and schedules, checked for cost, approvals, vetting and evals, then scaffolded as ordinary Claude Code files you own |
| `/token-coach:plan [what you pay]` | Am I on the right plan? Keep, downgrade or switch |
| `/token-coach:handoff` | Write `HANDOFF.md` so you can `/clear` without losing the thread |
| `/token-coach:settings [...]` | Every control: on, quiet or off; email digest; status line; rule packs; technique updates; the outcome report |

The same four (all but `handoff`, which needs the model) exist as a CLI,
`python3 scripts/cto.py status | task | plan | settings`, with `--json` and CI
exit codes, and as three MCP tools for Claude Desktop, Cursor and other
clients ([setup](https://tokencoach.dev/connector#local)).

## Use it outside Claude Code

The task check, the prompt check and the pause before irreversible steps don't
depend on Claude Code or on which model you use. Three ways to get them in
Codex, Cursor or any MCP client, lightest first: paste `tools/AGENTS.cto.md`
into your `AGENTS.md` (nothing to install), add the MCP server
(`codex mcp add cto -- python3 <path>/scripts/mcp_server.py`), or run
`cto task` from any terminal. Spend, plans and proof need Claude Code's own
logs, and say so elsewhere.

With CTO Pro there is also a hosted connector, `https://mcp.tokencoach.dev/mcp`,
for Claude (web and desktop), ChatGPT, Codex and Cursor: the task check, the
prompt check, a model cost compare and a planner for repeated API jobs
(classify, extract, tag: the cost per model with caching and half-price
batches, and the check to run before moving to a cheaper model), with no
install. What you ask is
answered in memory and never stored. Setup:
[tokencoach.dev/connector](https://tokencoach.dev/connector).

## Install

```bash
claude plugin install --marketplace tokencoach/token-coach token-coach
```

then fully quit and relaunch Claude Code (if it mentions four optional email
settings, skip them: they are only for the weekly email). That needs Claude
Code 2.1.292 or later; on an older one, use two commands:

```bash
claude plugin marketplace add tokencoach/token-coach
```
```bash
claude plugin install token-coach@token-coach-marketplace
```

For a team, add `--scope project` and commit the result: everyone who
opens the repository gets CTO. To see first whether you would gain anything at
all, `tools/qualify.py` is one file with no install that reads your history,
prints a verdict, and sends nothing ([tools/README.md](tools/README.md)).

The repository is private today, so installing needs access to it.

Enabling the plugin shows Claude Code's own settings dialog with four optional
fields for the weekly email; the password goes into your system's secure
store. Leave them empty for no email. Everything else needs no setup, and
CTO's always-on cost is about 500 tokens a session, as Claude Code's own
`claude plugin details` measures it.

**Updating.** Techniques and prices update on their own (see below). Code
updates come through the marketplace:

```bash
claude plugin marketplace update token-coach-marketplace
```
```bash
claude plugin update token-coach@token-coach-marketplace
```

then **fully quit and relaunch** Claude Code, not just open a new thread. An
update writes the new version to disk and `claude plugin list` will report it,
but the running app keeps the skills it registered at launch: until a full quit
and relaunch you can be running the new version's number and the old version's
behaviour. `cto dev check` warns if the running copy is stale. Use the fully
qualified name: the bare `claude plugin update token-coach` fails with "not
found" and leaves the old version installed.

**Uninstalling.** Three opt-in features write outside CTO's own folder: the
status line entry in `~/.claude/settings.json`, and rule blocks in `CLAUDE.md`
or `AGENTS.md` (which would keep costing tokens every session). Undo them
first, inside Claude Code: `/token-coach:settings uninstall` shows what it
would remove, changes nothing until you say yes, and backs up every file it
edits. Then, in a terminal:

```bash
claude plugin uninstall token-coach@token-coach-marketplace
```

CTO's data folder, `~/.claude/token-coach`, is kept either way (Claude Code's
`--keep-data` flag covers a different folder); delete it yourself when you are
sure. If you set up a weekly digest schedule, remove it where you created it.

Requirements: Claude Code with plugin support and `python3` on PATH. Standard
library only; nothing to `pip install`.

## What leaves your machine

- **Your transcripts, prompts and code: never.** All analysis is local.
- **What CTO keeps on this machine:** numbers (costs, token counts, which
  advice it gave), never prompt or code text, in `~/.claude/token-coach`.
  Only your account can open that folder, the same protection Claude Code gives
  its own transcripts; CTO re-checks it at every session start.
- **Technique and price updates:** once a day, a plain download of a manifest
  from `tokencoach.dev/corpus/` (published from this plugin's own repository),
  and the files only when they changed. It sends nothing about you or your
  usage, and every file is checked (sha256, schema, a denylist for shell text)
  before use. `/token-coach:settings sync off` stops it. If the download fails,
  CTO uses the copy it shipped with.
- **OpenRouter prices, only if you use OpenRouter:** once a day, a plain
  download of OpenRouter's public model price list from `openrouter.ai`, so
  non-Anthropic models are priced right. No key, nothing about you. Skipped on
  machines that don't use OpenRouter, and off with `sync off`.
- **Team reports, only if you join a team:** once a week, numbers only (the
  week, sessions, cost, cache read share, premium-model share, context overrun
  share, how often CTO spoke, how many suggestions worked, the plugin version)
  to `tokencoach.dev`, for your team's dashboard. Never prompts, code, paths or
  project names. `/token-coach:settings team preview` shows the exact JSON;
  `team leave` deletes your numbers on the server.
- **Citation checks, only when you ask:** `/token-coach:cto dev links`, and
  `knowledge_refresh.py` when it vets a new technique, request the pages the
  technique library cites, to find moved or dead sources. They send nothing
  about you.
- **Licence check: switched off in this version.** When Pro opens, once a day
  CTO sends your licence key and a one-way hash of your machine name to
  `live.dodopayments.com` (the payment provider; `test.dodopayments.com` only in its test mode) to confirm the licence.
  Nothing about your usage. Until then every feature is free and nothing is
  sent.
- **The email digest:** only if you set it up, through your own SMTP account,
  to your own inbox.
- **The outcome report, only if you turn it on:** off by default.
  `/token-coach:settings share` shows exactly what it holds (a random install
  id, the week, counts, buckets and technique ids, nothing else).
  `settings share on` sends that report to `tokencoach.dev` once a week, to
  learn which tips help across people; `settings share off` stops it and deletes
  what was sent.

## How it stays current

Techniques and prices are data, not code: `graph.json` holds every technique
with its fix, citation and the task size where it pays; `prices.json` holds
every model's price. A new model or a proven technique is a data update that
reaches every install within a day, with no release (once the repository is
public; until then, with the next plugin update). Each week, maintainer
agents check that CTO still tells the truth, which shipped techniques are
actually landing, and what is new worth adding; a human approves every change,
it must pass the eval, then it is published.

## How costs are computed

Every call in `~/.claude/projects/**/*.jsonl` is deduplicated and priced from
`skills/token-optimization/knowledge/prices.json` (verified 13 Sep 2026), per
million tokens: Sonnet 5 $2/$10, Opus 5 and Opus 4.5 to 4.8 $5/$25, Fable 5
and 5.1 $10/$50, Haiku 4.5 $1/$5, older Opus $15/$75, Sonnet 4.x $3/$15.
Cache reads are 0.1x input (0.025x on Fable 5.1 and Mythos 5.1); cache writes
1.25x for 5 minutes or 2x for 1 hour. An unknown model is priced as Sonnet 4.x
and marked `~`. Figures are API-equivalent value: on a Pro or Max plan that is
quota, not a bill.

## Helper agents

Cheap models for cheap jobs, so the main thread never carries bulk:

- **scout** (Haiku): wide read-only recon, returns a short digest
- **distiller** (Haiku): compresses logs, docs and PDF text before they enter context
- **critic** (Sonnet): adversarial review, ranked findings only

Claude delegates to them when it fits, or ask: "use the scout agent to...".

## Memory: where knowledge should live

CTO keeps its own usage memory in `~/.claude/token-coach/`, shared across
projects. For knowledge, it builds no new store: Claude Code and the filesystem
already have five tiers, and the real problem is knowledge in the wrong one.
`/token-coach:cto memory` audits placement:

| Tier | Where | Idle cost |
|---|---|---|
| 1. Always loaded | CLAUDE.md, AGENTS.md, memory index | full size, every session, every turn |
| 2. On demand | skills, HANDOFF.md, memory files, digests | about 30 to 60 tokens |
| 3. Session state | the conversation | grows until `/clear` |
| 4. External store | a memory MCP server | tool definitions in context |
| 5. Cold storage | git, docs not wired to the agent | zero |

Claude Code reads `AGENTS.md` when there is no `CLAUDE.md`, so one file can
serve every tool; keeping both as near-copies means paying twice and watching
them drift.

## What is coming (not built yet)

Listed so nothing is hidden. None of this is claimed above.

- **Proof of savings on a user with real waste.** The next milestone, and the
  condition for the "pays for itself" pitch.
- **A quality measure**: did the advice make results better, not just cheaper.
  After launch.
- **Cross-tool usage** (Cursor, Copilot) beside Claude Code.
- **A larger held-out test set**, then a decision on a small local model for
  understanding tasks in people's own words.
- **Router mode for API-key users**: route each request to the cheapest
  capable Claude tier, decided locally. Evaluating.

## Licensing

`scripts/entitlement.py` ships with `LICENSING_ENABLED = False`: every feature
is free and no licence check is made. The paid edition, when it ships, keeps
measuring, plan advice and the proof free, and puts coaching behind a
subscription with a 14-day trial, validated against Lemon Squeezy with a day of
caching and a week of offline grace, so a billing outage never blocks a session.

## Limitations

- Claude Code only.
- Context % is estimated from the last API call; `/context` is exact.
- Fast-mode pricing is not modelled.
- The overhead audit scans the standard config locations; connectors managed by
  the desktop app show in `/context` but not in the scan.

## Layout

```
claude-token-coach/
├── .claude-plugin/        plugin.json, marketplace.json
├── commands/              cto, task, plan, handoff, settings
├── playbooks/             the detailed flows `cto` and `settings` follow
├── agents/                scout, distiller, critic
├── hooks/hooks.json       the advisor, the session logger, the session-start check
├── scripts/               everything that computes; stdlib Python
├── skills/token-optimization/
│   └── knowledge/         graph.json, prices.json, manifest.json (the corpus)
└── tools/qualify.py       the zero-install qualifier
```

## Prior art

[headroom](https://github.com/henchmarketing-rgb/headroom) does the context
bar well and independently validated reading the real JSONL. CTO's status line
covers the same ground and adds cache warmth and cost, and CTO acts on the
number rather than only showing it; running both would contend for the status
line slot.

© 2026 Token Coach (tokencoach.dev). Licensed under the Elastic License 2.0; see LICENSE.
