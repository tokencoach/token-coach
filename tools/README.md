# tools/qualify.py — the zero-install qualifier

One file. No install, no dependencies, no network, no writes. It reads Claude
Code transcripts already on the runner's disk, prints a verdict, and stops.

```bash
curl -fsSL https://raw.githubusercontent.com/tokencoach/token-coach/main/tools/qualify.py -o qualify.py
python3 qualify.py
```

> **This URL does not work yet.** The repo is private, so the raw link returns
> 404 and nobody outside the org can run the qualifier or install the plugin.
> See `docs/go-public.md`. Until that is done, share the file directly rather
> than the command, or the first thing a prospect experiences is a 404.

## Why it exists

Qualifying someone used to require installing the plugin, which inverts the
funnel: you are asking for adoption *before* they know it helps. This asks for
ten seconds instead, and it can tell them **not** to bother — which is the only
reason a stranger would believe the rest.

## Why it is safe to send to someone who does not know you

- **Imports are `json, os, sys, glob, datetime`.** No `urllib`, no `requests`,
  no `socket`, no `subprocess`. Verifiable in one grep.
- **It never writes to disk** and it never uploads anything.
- **The paste-back line contains no paths, project names, prompts or code** —
  only aggregate numbers and a verdict. Safe to send back in a DM.
- It is under 200 lines. Tell people to read it; that is the point.

## Known limit — state it, do not hide it

Claude Code deletes transcripts after about 30 days
(`cleanupPeriodDays`), so this sees a **recent sample**, not full history. The
installed plugin keeps its own durable per-session log and will therefore report
higher totals. The script says so in its output.

The **percentages** (cache warmth, overrun rate, premium share) are the reliable
part and are what the verdict uses. The dollar figure is a sample estimate.

## Reading the verdict

| Verdict | Meaning |
|---|---|
| `QUALIFIED` | Two or more axes have room, or cache is under 75%. A good stage-4 test case. |
| `MARGINAL` | One axis has room. Worth a look, not worth rearranging a week. |
| `ALREADY EFFICIENT` | Little to gain. The script says so plainly and tells them not to bother. |

## Who is structurally likely to qualify

**API-key, Bedrock and Vertex users, not Max subscribers.** The cached prefix
lives one hour on a Pro/Max subscription and **five minutes** on an API key, a
cloud provider, or once a subscriber is drawing on usage credits. That is twelve
times less slack, so cold caches are far more common there — and those users
also receive a real invoice, so they care about the number.
