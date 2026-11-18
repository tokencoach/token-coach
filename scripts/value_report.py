#!/usr/bin/env python3
"""Was it worth it? — the honest version, shown when the trial ends.

This is the conversion moment, which makes it the single easiest place in the
product to lie. Everything here is built so that it cannot.

Three rules it will not break:

  1. **Only graded recommendations count.** Prompt caching saves far more than
     anything CTO does, and Claude Code does it automatically. Claiming it would
     roughly triple the headline number and every digit would be stolen.
  2. **Attribute to the technique, not the metric.** A saving is credited to the
     best-practice node the advice came from, so the report says WHICH idea paid
     — that is the knowledge engine proving itself, not a cache graph wobbling.
  3. **"Nothing yet" is a valid and expected answer.** A user with no headroom
     will see a zero, and the right move is to tell them not to subscribe. A
     conversion screen that cannot say "don't buy" is a conversion screen nobody
     should believe.

  value_report.py [--days 14] [--json]
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
GRN, AMB, RED, COP = "\033[32m", "\033[33m", "\033[31m", "\033[38;5;173m"


def node_titles():
    """metric -> the best-practice node that metric's advice comes from."""
    try:
        import knowledge as K
        g = K.load_graph() or {}
        by = {n["id"]: n.get("title", n["id"]) for n in g.get("nodes") or []}
        return g.get("metric_to_node") or {}, by
    except Exception:
        return {}, {}


def build(days=14):
    import roi_ledger as R
    hist, led = R.load_history(), R.load_ledger()
    cut = time.time() - days * 86400
    recs = [r for r in led if (r.get("ts") or 0) >= cut]

    m2n, titles = node_titles()
    made = len(recs)
    gradeable = wins = 0
    no_headroom = pending = 0
    credited = {}          # node id -> [lo, hi]

    for rec in recs:
        try:
            g = R.grade(rec, hist)
        except Exception:
            continue
        if g.get("status") != "graded":
            pending += 1
            continue
        gradeable += 1
        if not g.get("material"):
            no_headroom += 1
            continue
        if (g.get("moved") or 0) <= 0:
            continue
        vals = [v for v in (g.get("d1"), g.get("d2")) if v is not None]
        if not vals or max(vals) <= 0:
            continue
        wins += 1
        nid = m2n.get(g.get("metric") or "", g.get("metric") or "unknown")
        lo, hi = credited.get(nid, (0.0, 0.0))
        credited[nid] = (lo + max(0.0, min(vals)), hi + max(vals))

    total_lo = sum(v[0] for v in credited.values())
    total_hi = sum(v[1] for v in credited.values())
    cost, breakdown = R.cto_cost(days)

    return {"days": days, "made": made, "gradeable": gradeable, "wins": wins,
            "no_headroom": no_headroom, "pending": pending,
            "credited": [{"node": k, "title": titles.get(k, k),
                          "lo": round(v[0], 2), "hi": round(v[1], 2)}
                         for k, v in sorted(credited.items(),
                                            key=lambda kv: -kv[1][1])],
            "saving_lo": round(total_lo, 2), "saving_hi": round(total_hi, 2),
            "own_cost": round(cost, 2), "own_breakdown": breakdown}


def verdict(d):
    if d["wins"] and d["saving_lo"] > d["own_cost"]:
        return ("worth it",
                f"CTO verified ${d['saving_lo']:,.2f}"
                + (f"–${d['saving_hi']:,.2f}" if d["saving_hi"] > d["saving_lo"] else "")
                + f" of savings against its own ${d['own_cost']:,.2f}.")
    if d["wins"]:
        return ("too close to call",
                "A gain was verified, but not clearly larger than what CTO itself "
                "cost. Keep the free tier and look again in a fortnight.")
    if d["made"] == 0:
        return ("nothing to judge",
                "CTO made no suggestions in this window, so there is nothing to grade "
                "yet. It speaks up when something is worth it.")
    efficient = d["gradeable"] and d["no_headroom"] >= d["gradeable"]
    return ("not yet",
            "Nothing CTO suggested has measurably paid off on your data"
            + (", mostly because there was little to improve" if efficient else "")
            + ", so don't pay for it on this evidence. Keep it running free; it will "
            "tell you the day something is proven.")


def main():
    days = 14
    args = sys.argv[1:]
    if "--days" in args:
        try:
            days = int(args[args.index("--days") + 1])
        except (IndexError, ValueError):
            pass
    d = build(days)
    v, line = verdict(d)
    if "--json" in args:
        d["verdict"], d["verdict_line"] = v, line
        print(json.dumps(d, indent=2))
        return

    print(f"\n  {BOLD}WAS CTO WORTH IT?{RESET} {DIM}· last {d['days']} days{RESET}\n")
    try:
        import units
        if units.report_note():
            print(f"  {units.report_note()}")
    except Exception:
        pass
    print(f"  {DIM}recommendations made{RESET}      {d['made']}")
    print(f"  {DIM}gradeable so far{RESET}          {d['gradeable']}"
          + (f" {DIM}({d['pending']} too recent to grade){RESET}" if d["pending"] else ""))
    print(f"  {DIM}produced a verified gain{RESET}  {d['wins']}")
    if d["no_headroom"]:
        print(f"  {DIM}no headroom / within noise{RESET} {d['no_headroom']}"
              f"  {DIM}(little there to improve){RESET}")

    if d["credited"]:
        print(f"\n  {BOLD}WHICH IDEA PAID{RESET}")
        for c in d["credited"]:
            rng = (f"${c['lo']:,.2f}" if abs(c['hi'] - c['lo']) < 0.005
                   else f"${c['lo']:,.2f}–${c['hi']:,.2f}")
            print(f"  {GRN}+{RESET} {rng:<16} {c['title']} {DIM}({c['node']}){RESET}")

    print(f"\n  {BOLD}THE NUMBERS{RESET}")
    if d["saving_hi"] > 0:
        rng = (f"${d['saving_lo']:,.2f}" if abs(d['saving_hi'] - d['saving_lo']) < 0.005
               else f"${d['saving_lo']:,.2f}–${d['saving_hi']:,.2f}")
        print(f"  verified saving   {rng}")
    else:
        print(f"  verified saving   {DIM}—   (nothing has been proven yet){RESET}")
    print(f"  CTO's own cost    ${d['own_cost']:,.2f}"
          f"  {DIM}{d['own_breakdown'].get('detail','') if isinstance(d['own_breakdown'], dict) else ''}{RESET}")

    colour = {"worth it": GRN, "too close to call": AMB,
              "not yet": COP, "nothing to judge": DIM}[v]
    print(f"\n  {colour}{BOLD}{v.capitalize()}.{RESET}  {line}")
    print(f"  {DIM}Only graded recommendations count here. Prompt caching saves far "
          f"more, but Claude Code does that automatically, so it is not ours to "
          f"claim.{RESET}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  value report unavailable ({e})")
    sys.exit(0)
