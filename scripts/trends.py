#!/usr/bin/env python3
"""token-coach trends — spend, cache health, and session shape over time,
rendered from ~/.claude/token-coach/history.jsonl (written by the SessionEnd
hook; one record per session).

Usage: trends.py [days]   (default 14; terminal chart, local data only)
"""
import json
import os
import sys
from datetime import datetime, timedelta

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
BLOCKS = "▁▂▃▄▅▆▇█"
BAR_W = 30


def load():
    """Last record per session_id (SessionEnd can fire more than once)."""
    path = os.path.join(BASE, "history.jsonl")
    by_session = {}
    try:
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                key = e.get("session_id") or e.get("logged_at")
                if key:
                    by_session[key] = e
    except OSError:
        return []
    return sorted(by_session.values(), key=lambda e: e.get("logged_at") or "")


def spark(vals, lo=None, hi=None):
    if not vals:
        return ""
    lo = min(vals) if lo is None else lo
    hi = max(vals) if hi is None else hi
    span = (hi - lo) or 1
    return "".join(BLOCKS[min(7, int((v - lo) / span * 7.999))] for v in vals)


def main():
    days = 14
    for a in sys.argv[1:]:
        if a.isdigit():
            days = max(2, min(90, int(a)))
    ents = load()
    print(f"TOKEN-COACH TRENDS · last {days} days · from local session history")
    if not ents:
        print("  history is empty — it fills as sessions end (SessionEnd hook).")
        print("  Come back after a few sessions; /token-coach:cto spend works immediately.")
        return

    today = datetime.now().date()
    dates = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    per = {d: {"cost": 0.0, "sessions": 0, "calls": 0, "prompt": 0, "cr_w": 0.0}
           for d in dates}
    for e in ents:
        try:
            d = datetime.fromisoformat(e.get("logged_at")).date()
        except (ValueError, TypeError):
            continue
        if d not in per:
            continue
        p = per[d]
        p["cost"] += float(e.get("cost") or 0)
        p["sessions"] += 1
        p["calls"] += int(e.get("calls") or 0)
        prompt = int(e.get("prompt") or 0)
        p["prompt"] += prompt
        p["cr_w"] += float(e.get("read_share") or 0) * prompt

    active = [d for d in dates if per[d]["sessions"]]
    if not active:
        print(f"  no sessions logged in the last {days} days "
              f"({len(ents)} total in history — try a longer window)")
        return

    # ---- daily spend bars ----
    max_cost = max(per[d]["cost"] for d in dates) or 1
    print(f"\nDAILY SPEND (API-equivalent)")
    try:
        import units
        if units.report_note():
            print(f"  {units.report_note()}")
    except Exception:
        pass
    for d in dates:
        p = per[d]
        if not p["sessions"] and per[dates[0]]["sessions"] == 0 and d < active[0]:
            continue  # skip leading empty days
        bar = "█" * max(1 if p["cost"] > 0 else 0, round(p["cost"] / max_cost * BAR_W))
        warm = (p["cr_w"] / p["prompt"] * 100) if p["prompt"] else None
        warm_s = f"cache {warm:3.0f}%" if warm is not None else "         "
        print(f"  {d:%a %d %b}  {bar:<{BAR_W}} ${p['cost']:7.2f}  "
              f"{p['sessions']:2d} sess  {warm_s}")

    # ---- summary strip ----
    costs = [per[d]["cost"] for d in dates]
    total = sum(costs)
    half = days // 2
    prev_half, this_half = sum(costs[:half]), sum(costs[half:])
    if prev_half > 0.01:
        delta = (this_half - prev_half) / prev_half * 100
        arrow = "▲" if delta > 5 else ("▼" if delta < -5 else "≈")
        trend = f"{arrow} {delta:+.0f}% vs prior {days - half} days"
    else:
        trend = "no prior-period baseline yet"
    warm_all = [per[d]["cr_w"] / per[d]["prompt"] * 100 for d in dates if per[d]["prompt"]]
    print(f"\n  total ${total:.2f} over {len(active)} active days · "
          f"daily avg ${total / max(1, len(active)):.2f} · {trend}")
    print(f"  spend    {spark(costs)}")
    if len(warm_all) > 1:
        print(f"  cache%   {spark(warm_all, lo=0, hi=100)}   "
              f"(latest {warm_all[-1]:.0f}%, healthy ≥70)")

    # ---- biggest sessions in window ----
    in_window = [e for e in ents
                 if (e.get("logged_at") or "")[:10] >= dates[0].isoformat()]
    big = sorted(in_window, key=lambda e: -float(e.get("cost") or 0))[:3]
    if big:
        print("\nBIGGEST SESSIONS")
        for e in big:
            models = e.get("models") or {}
            top_model = max(models, key=models.get).replace("claude-", "") if models else "?"
            print(f"  ${float(e.get('cost') or 0):7.2f}  {(e.get('logged_at') or '')[:10]}  "
                  f"{int(e.get('calls') or 0):3d} calls · {top_model} · "
                  f"cache {float(e.get('read_share') or 0) * 100:.0f}%")

    print("\n  deeper: /token-coach:cto spend (windows) · /token-coach:cto my habits (habits)")


if __name__ == "__main__":
    main()
