#!/usr/bin/env python3
"""Did the user act on the tip? The proof protocol's primary endpoint.

For each recommendation in the ledger, shown or held back, look at what
happened in that session over the next ADOPT_PROMPTS prompts and record whether
an action the tip asked for took place. Held tips are read exactly the same
way: their rate is what people do anyway, so "fired minus held" is what the
tip itself caused (docs/proof-protocol.md).

What counts, read from the transcript (verified against real ones, 2026-10-30):
  compact    a `/compact` command, or a compaction summary
  model      a `/model` command
  handoff    a write to HANDOFF.md, or the token-coach:handoff skill
  subagent   an Agent (or Task) tool call
  skill      a Skill tool call
  plan       a record in plan permission mode
  effort     a later turn at a lower reasoning effort than the last one before
  restart    `/clear` is never written down (it opens a new transcript), so: the
             session stopped inside the window and a new session in the same
             project began within RESTART_GAP_S. Weaker, but read identically in
             both arms, so the comparison stays fair.

Zero token cost: runs after a session ends, never in the token path. Results are
appended to adoption.jsonl, one line per decided recommendation, never edited.

  adoption.py sweep [days]   decide every recommendation whose window has closed
  adoption.py report [days]  adoption, shown versus held back
"""
import json
import math
import os
import sys
import time
from datetime import datetime
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
OUT = os.path.join(BASE, "adoption.jsonl")
PROJECTS = os.path.join(os.path.expanduser("~"), ".claude", "projects")

ADOPT_PROMPTS = 10          # the window, in user prompts after the tip
SETTLE_S = 6 * 3600         # a session idle this long has said all it will
RESTART_GAP_S = 30 * 60

CONTEXT = ("compact", "handoff", "restart")
MODEL = ("model", "effort")
BY_KEY = {"ctx85": CONTEXT, "ctx70": CONTEXT, "ctx50": ("subagent",),
          "rightsize": MODEL + ("handoff", "restart")}
BY_NODE = {
    "build-a-skill": ("skill",),
    "subagents-for-exploration": ("subagent",),
    "handoff-note": ("handoff", "restart"),
    "clear-between-tasks": ("restart", "compact"),
    "compaction-cost": CONTEXT, "context-hygiene": CONTEXT, "context-budget": CONTEXT,
    "model-selection": MODEL, "effort-thinking": MODEL, "deterministic-vs-exploratory": MODEL,
    "plan-mode": ("plan",),
}
EFFORT_RANK = {"low": 0, "medium": 1, "high": 2, "xhigh": 3, "max": 4}


def expected(rec):
    """The actions that would count as acting on this recommendation, or ()."""
    if rec.get("node") in BY_NODE:
        return BY_NODE[rec["node"]]
    if rec.get("key") in BY_KEY:
        return BY_KEY[rec["key"]]
    # rows written before the key was stored: read the band from the message
    msg = (rec.get("message") or "").lower()
    if "premium model" in msg:
        return BY_KEY["rightsize"]
    if rec.get("kind") == "context":
        import re
        m = re.search(r"(\d{2,3})%", msg)
        pct = int(m.group(1)) if m else 0
        return BY_KEY["ctx85" if pct >= 85 else "ctx70" if pct >= 70 else "ctx50"]
    return ()


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def _transcript(sid):
    hits = glob(os.path.join(PROJECTS, "*", f"{sid}.jsonl"))
    return hits[0] if hits else None


def _is_prompt(d):
    if d.get("type") != "user" or d.get("isMeta"):
        return False
    c = (d.get("message") or {}).get("content")
    return isinstance(c, str) and c.strip() and not c.lstrip().startswith("<")


def observe(path, since):
    """→ (actions seen, prompts after, settled) for the window after `since`."""
    seen, prompts, last_effort_before, last_ts = set(), 0, None, None
    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            t = _ts(d.get("timestamp"))
            if t is not None:
                last_ts = t
            eff = EFFORT_RANK.get(str(d.get("effort") or ""))
            if t is None or t < since:
                if d.get("type") == "assistant" and eff is not None:
                    last_effort_before = eff
                continue
            if _is_prompt(d):
                prompts += 1
                if prompts > ADOPT_PROMPTS:
                    break
            c = (d.get("message") or {}).get("content")
            if d.get("type") == "user" and isinstance(c, str):
                if c.startswith("<command-name>/compact"):
                    seen.add("compact")
                elif c.startswith("<command-name>/model"):
                    seen.add("model")
            if d.get("isCompactSummary"):
                seen.add("compact")
            if d.get("permissionMode") == "plan":
                seen.add("plan")
            if d.get("type") == "assistant":
                if eff is not None and last_effort_before is not None and eff < last_effort_before:
                    seen.add("effort")
                for b in c if isinstance(c, list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name, inp = b.get("name"), b.get("input") or {}
                    if name in ("Agent", "Task"):
                        seen.add("subagent")
                    elif name == "Skill":
                        seen.add("skill")
                        if "handoff" in str(inp.get("skill") or inp.get("name") or ""):
                            seen.add("handoff")
                    elif name in ("Write", "Edit") and str(inp.get("file_path", "")).endswith("HANDOFF.md"):
                        seen.add("handoff")
                    elif name == "EnterPlanMode":
                        seen.add("plan")
    idle = time.time() - (last_ts or 0)
    settled = prompts > ADOPT_PROMPTS or idle > SETTLE_S
    if settled and prompts <= ADOPT_PROMPTS and last_ts:
        # stopped inside the window: did a fresh session in this project follow?
        for other in glob(os.path.join(os.path.dirname(path), "*.jsonl")):
            if other == path:
                continue
            try:
                with open(other, errors="replace") as fh:
                    for line in fh:
                        t = _ts(json.loads(line).get("timestamp"))
                        if t is not None:
                            if 0 <= t - last_ts <= RESTART_GAP_S:
                                seen.add("restart")
                            break
            except (OSError, ValueError):
                continue
    return seen, min(prompts, ADOPT_PROMPTS), settled


def decided():
    out = {}
    try:
        with open(OUT, errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    out[r["id"]] = r
                except (ValueError, KeyError):
                    continue
    except OSError:
        pass
    return out


def sweep(days=30):
    """Decide every recommendation whose window has closed. → number decided."""
    import roi_ledger as R
    done = decided()
    cutoff = time.time() - days * 86400
    new = []
    for rec in R.load_ledger(include_held=True):
        if rec.get("id") in done or float(rec.get("ts") or 0) < cutoff:
            continue
        want = expected(rec)
        path = _transcript(rec.get("session_id") or "") if want else None
        if not path:
            continue
        try:
            seen, prompts, settled = observe(path, float(rec["ts"]))
        except OSError:
            continue
        if not settled:
            continue
        new.append({"id": rec["id"], "arm": rec.get("arm") or "fired", "node": rec.get("node"),
                    "kind": rec.get("kind"), "expected": list(want), "seen": sorted(seen),
                    "adopted": bool(seen & set(want)), "prompts_after": prompts,
                    "decided_at": round(time.time())})
    if new:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(OUT, "a") as f:
            for r in new:
                f.write(json.dumps(r) + "\n")
    return len(new)


def compare(rows):
    """→ dict for fired versus held: n, adopted, rates, difference with a 95% interval."""
    arms = {a: [r for r in rows if r["arm"] == a] for a in ("fired", "held")}
    out = {}
    for a, rs in arms.items():
        n = len(rs)
        k = sum(1 for r in rs if r["adopted"])
        out[a] = {"n": n, "adopted": k, "rate": (k / n) if n else None}
    f, h = out["fired"], out["held"]
    if f["n"] and h["n"]:
        diff = f["rate"] - h["rate"]
        se = math.sqrt(f["rate"] * (1 - f["rate"]) / f["n"] + h["rate"] * (1 - h["rate"]) / h["n"])
        out["difference"] = {"value": diff, "low": diff - 1.96 * se, "high": diff + 1.96 * se}
    return out


def report(days=60):
    cutoff = time.time() - days * 86400
    rows = [r for r in decided().values() if r.get("decided_at", 0) >= cutoff]
    c = compare(rows)
    print(f"CTO ADOPTION · last {days} days · did people act on the tip?\n")
    for a, label in (("fired", "shown"), ("held", "held back")):
        x = c[a]
        rate = f"{x['rate']:.0%}" if x["rate"] is not None else "no data"
        print(f"  {label:<10} {x['adopted']:>4} of {x['n']:<4} acted   {rate}")
    d = c.get("difference")
    if d:
        verdict = ("the tips cause action" if d["low"] > 0 else
                   "the tips make people act less" if d["high"] < 0 else "too close to call yet")
        print(f"\n  difference {d['value']:+.0%} (95% interval {d['low']:+.0%} to {d['high']:+.0%}): {verdict}")
    else:
        print("\n  Needs decided tips in both arms; the held arm fills at 1 in 5.")
    return 0


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "report"
    days = int(args[1]) if len(args) > 1 and args[1].isdigit() else (30 if cmd == "sweep" else 60)
    if cmd == "sweep":
        print(f"decided {sweep(days)} recommendation(s)")
        return 0
    return report(days)


if __name__ == "__main__":
    sys.exit(main())
