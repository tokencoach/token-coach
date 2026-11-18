#!/usr/bin/env python3
"""CTO cache report: where the prompt cache was lost, why, and what to change.

Claude Code re-sends the whole conversation on every request; the prompt cache
is what makes that cheap. When the cache is lost, the next request reprocesses
everything at full price, and on a plan that eats the usage limits fast.

Claude Code's own `/usage` shows the cache line for the session you are in.
This adds what it does not: every session over the last N days, each lost cache
sorted by cause, what the losses cost, which cache lifetime your requests
really get, and the one change that would have avoided the most.

Read from the session files Claude Code already keeps on this machine. Nothing
is sent anywhere. Causes are inferred from those files:
  idle       the gap since the previous request was longer than the cache lifetime
  model      the model changed between two requests in one session
  other      neither of the above: tool definitions changed, effort or fast mode
             was toggled, images were dropped, or Claude Code was upgraded
A rebuild right after /compact is expected and is counted apart.

  cache_report.py [--days N] [--json]
"""
import json
import os
import sys
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usage_report as U  # noqa: E402

MIN_PROMPT = 20_000      # below this a lost cache costs too little to report
MISS_SHARE = 0.50        # under half the prompt from cache = the prefix was lost
TTL = {"1h": 3600, "5m": 300}
SOURCE = "https://code.claude.com/docs/en/prompt-caching"


def sessions(since):
    """{session: [events]} for the main conversation only, in time order. An
    event is a deduped API call, or a compaction marker."""
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    out, seen = {}, set()
    for path in glob(os.path.join(root, "*", "*.jsonl")):
        try:
            if os.path.getmtime(path) < since:
                continue
            fh = open(path, errors="replace")
        except OSError:
            continue
        sid = os.path.basename(path)[:-len(".jsonl")]
        ev = []
        with fh:
            for line in fh:
                compact = '"compact_boundary"' in line
                if not compact and ('"assistant"' not in line or '"usage"' not in line):
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                ts = U.parse_ts(d.get("timestamp"))
                if ts is None or d.get("isSidechain"):
                    continue
                if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
                    ev.append({"ts": ts, "compact": True})
                    continue
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message") or {}
                u, model = msg.get("usage") or {}, msg.get("model") or ""
                if not u or model in ("", "<synthetic>"):
                    continue
                key = msg.get("id") or d.get("requestId") or d.get("uuid")
                if key in seen:
                    continue
                seen.add(key)
                cc = u.get("cache_creation") or {}
                c5, c1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
                if c5 is None and c1 is None:
                    c5, c1 = int(u.get("cache_creation_input_tokens") or 0), 0
                ev.append({"ts": ts, "model": model, "inp": int(u.get("input_tokens") or 0),
                           "cr": int(u.get("cache_read_input_tokens") or 0),
                           "c5": int(c5 or 0), "c1": int(c1 or 0)})
        if ev:
            ev.sort(key=lambda e: e["ts"])
            out[sid] = ev
    return out


def analyse(days=30):
    import time
    since = time.time() - days * 86400
    tot = {"calls": 0, "prompt": 0, "read": 0, "w5": 0, "w1": 0}
    causes = {k: {"n": 0, "tokens": 0, "usd": 0.0} for k in ("idle", "model", "other")}
    expected = {"n": 0, "tokens": 0}
    idle_gaps, n_sessions = [], 0
    would_1h = 0.0       # what the idle losses under an hour cost, on a five-minute cache
    for ev in sessions(since).values():
        prev, compacted, counted = None, False, False
        for e in ev:
            if e.get("compact"):
                compacted = True
                continue
            prompt = e["inp"] + e["cr"] + e["c5"] + e["c1"]
            if e["ts"] >= since:
                counted = True
                tot["calls"] += 1
                tot["prompt"] += prompt
                tot["read"] += e["cr"]
                tot["w5"] += e["c5"]
                tot["w1"] += e["c1"]
            if (prev and e["ts"] >= since and prompt >= MIN_PROMPT
                    and e["cr"] < MISS_SHARE * prompt):
                pprompt = prev["inp"] + prev["cr"] + prev["c5"] + prev["c1"]
                lost = min(prompt - e["cr"], pprompt)       # what should have been a read
                price = U.price_at(e["model"], prompt)[0]
                wx = U.CACHE_1H_X if e["c1"] >= e["c5"] else U.CACHE_5M_X
                extra = lost * price * (wx - U.cache_read_x(e["model"])) / 1e6
                gap = e["ts"] - prev["ts"]
                ttl = TTL["1h"] if prev["c1"] > prev["c5"] else TTL["5m"]
                if compacted:
                    expected["n"] += 1
                    expected["tokens"] += lost
                else:
                    cause = ("model" if e["model"] != prev["model"]
                             else "idle" if gap >= 0.95 * ttl else "other")
                    c = causes[cause]
                    c["n"] += 1
                    c["tokens"] += lost
                    c["usd"] += extra
                    if cause == "idle":
                        idle_gaps.append(gap)
                        if ttl == TTL["5m"] and gap < TTL["1h"]:
                            would_1h += extra
            compacted = False
            prev = e
        n_sessions += counted
    writes = tot["w5"] + tot["w1"]
    ttl_name = None if not writes else ("1h" if tot["w1"] >= tot["w5"] else "5m")
    lost_usd = sum(c["usd"] for c in causes.values())
    top = max(causes, key=lambda k: causes[k]["usd"]) if lost_usd > 0 else None
    idle_gaps.sort()
    return {"days": days, "sessions": n_sessions, "calls": tot["calls"],
            "hit_rate": (tot["read"] / tot["prompt"]) if tot["prompt"] else None,
            "ttl": ttl_name, "share_1h": (tot["w1"] / writes) if writes else None,
            "causes": causes, "expected_rebuilds": expected, "lost_usd": lost_usd,
            "lost_tokens": sum(c["tokens"] for c in causes.values()), "top_cause": top,
            "median_idle_gap_min": (idle_gaps[len(idle_gaps) // 2] / 60) if idle_gaps else None,
            "idle_under_1h_usd": would_1h, "source": SOURCE}


def advice(r):
    """-> (headline, fix). The one change that would have avoided the most."""
    top, c = r["top_cause"], r["causes"]
    if r["hit_rate"] is None:
        return ("No Claude Code sessions in this window.", "Nothing to do.")
    if not top or r["lost_usd"] < 0.50:
        return (f"Your cache is healthy: {r['hit_rate'] * 100:.0f}% of what Claude Code sent was "
                f"read from cache.", "Nothing to change.")
    if top == "idle":
        gap = r["median_idle_gap_min"] or 0
        if r["ttl"] == "5m":
            if r["idle_under_1h_usd"] >= 0.5 * c["idle"]["usd"]:
                return (f"Breaks cost you the most: {c['idle']['n']} times the cache expired while "
                        f"you were away (typical gap {gap:.0f} min) and the next reply re-read "
                        f"everything.",
                        'Your requests get a five-minute cache. Set "promptCacheTtl": "1h" in '
                        "~/.claude/settings.json (Claude Code 2.1.242 or later). Cache writes then "
                        "cost more, so it pays only if you often pause for more than five minutes, "
                        "which this record says you do.")
            return (f"Breaks cost you the most: {c['idle']['n']} times the cache expired while you "
                    f"were away (typical gap {gap:.0f} min).",
                    "Most of those breaks were longer than an hour, so a longer cache would not "
                    "have helped. Before a long break in a big session, write a handoff note and "
                    "/clear; come back to a small context.")
        return (f"Breaks longer than an hour cost you the most: {c['idle']['n']} times the cache "
                f"expired (typical gap {gap:.0f} min) and the next reply re-read everything.",
                "Before a break of an hour or more in a big session, run /token-coach:handoff and "
                "/clear, then start from the note. Leave idle compaction on: it shrinks a 200k+ "
                "session before the hour runs out.")
    if top == "model":
        return (f"Switching model mid-session cost you the most: {c['model']['n']} switches, each "
                f"re-reading the whole conversation, because every model has its own cache.",
                "Pick the model at the start of a session. For a short side question on another "
                "model, use a subagent: it has its own small context.")
    return (f"{c['other']['n']} times the cache was lost with no break and no model switch.",
            "The usual causes: a plugin or MCP server changed the tool list, effort or fast mode "
            "was toggled, or Claude Code was upgraded. Right after the next slow reply, run /usage: "
            "its 'Prompt cache' line names the likely cause (Claude Code 2.1.260 or later).")


def render(r):
    import units
    head, fix = advice(r)
    print(f"CTO CACHE REPORT · last {r['days']} days · {r['sessions']} sessions, {r['calls']} requests")
    note = units.report_note()
    if note:
        print(f"  {note}")
    if r["hit_rate"] is None:
        print(f"\n  {head}")
        return
    ttl = {"1h": "one hour", "5m": "five minutes"}.get(r["ttl"], "unknown")
    print(f"\n  Read from cache: {r['hit_rate'] * 100:.0f}% of everything sent")
    print(f"  Cache lifetime your main conversation gets: {ttl}"
          + (f" ({r['share_1h'] * 100:.0f}% of cache writes were one-hour)" if r["share_1h"] is not None else ""))
    print(f"\n  Lost caches (the next reply re-read the conversation at full price):")
    names = {"idle": "after a break longer than the cache lifetime", "model": "after a model switch",
             "other": "other (tool list, effort, fast mode, upgrade)"}
    for k in ("idle", "model", "other"):
        c = r["causes"][k]
        print(f"    {c['n']:>4}  {names[k]:<46} {U.tok(c['tokens']):>8} re-read   {units.label(c['usd'])}")
    e = r["expected_rebuilds"]
    print(f"    {e['n']:>4}  {'after /compact (expected, not a loss)':<46} {U.tok(e['tokens']):>8}")
    print(f"\n  {head}")
    print(f"  THE FIX: {fix}")
    print(f"\n  For the session you are in, /usage shows the same thing live. Rules: {SOURCE}")


def main():
    args = sys.argv[1:]
    days = 30
    if "--days" in args:
        try:
            days = max(1, int(args[args.index("--days") + 1]))
        except (IndexError, ValueError):
            pass
    r = analyse(days)
    if "--json" in args:
        head, fix = advice(r)
        print(json.dumps({**r, "headline": head, "fix": fix}, indent=1))
        return 0
    render(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
