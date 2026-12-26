#!/usr/bin/env python3
"""Are you on the right Claude plan? Including "downgrade" and "stop paying us".

This is the clearest example of value a vendor structurally will not give you.
Anthropic ships /usage and /insights, and both are good, but neither will ever
open with "you are paying for twice the plan you need". We will, because the
only reason anyone believes the rest of our numbers is that we say the
unprofitable thing when it is true.

Three cases, and all three are real:

  1. On a subscription, consuming far MORE than it costs  -> stay, you are winning
  2. On a subscription, consuming far LESS than it costs  -> downgrade
  3. On pay-as-you-go API, consuming more than a plan costs -> switch to a plan

Case 3 is the one that moves the most money and the one nobody is told about.

Plan limits bind on a rolling 5-hour window, NOT a monthly total, so this also
computes peak burst. A light month with one brutal afternoon still needs the
bigger plan, and advice based on the monthly average alone would be wrong for
exactly the people who care.

  plan_advisor.py [--pay 100] [--api] [--days 30] [--json]
"""
import json
import math
import re
import os
import sys
from datetime import datetime

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

WINDOW_H = 5          # Claude plan usage windows are 5 hours
STAY_MULTIPLE = 2.0   # consuming >2x the plan price: clearly keep it
DOWNGRADE_UNDER = 0.5 # consuming <0.5x the plan price: clearly overpaying

# Monthly USD, billed monthly. Verified 2026-11-08 against claude.com/pricing,
# which now names the individual plans Pro, Max and Ultra (Pro is $17 a month on
# annual billing). site/plan-check.js carries the same table and the same
# decide(): tests/test_plan_parity.py keeps the two in step.
PLANS = [("Free", 0.0), ("Pro", 20.0), ("Max", 100.0), ("Ultra", 200.0)]
PRICES_CHECKED = "2026-11-08"


def history(days):
    import time
    cut = time.time() - days * 86400
    out = []
    try:
        with open(os.path.join(BASE, "history.jsonl"), encoding="utf-8",
                  errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                try:
                    ts = datetime.fromisoformat(d.get("logged_at", "")).timestamp()
                except ValueError:
                    continue
                if ts >= cut:
                    out.append((d.get("session_id") or d.get("logged_at"), ts,
                                float(d.get("cost") or 0)))
    except OSError:
        pass
    # A session is logged again every time it ends, including after each resume,
    # and each line carries the session's cumulative cost. Keep the last line per
    # session: summing them all overstated spend about 6x (2026-09-25).
    # This one decides "downgrade" versus "keep", so it matters most here.
    last = {}
    for sid, ts, cost in out:
        last[sid] = (ts, cost)
    return sorted(last.values())


def usage_points(days):
    """→ ([(ts, cost)] one per API call, sessions) from the transcripts.

    The transcripts are the ground truth for WHEN consumption happened. The
    session log is not: it stores each session's cumulative cost at the time
    the session last ended, so a session resumed over three weeks lands wholly
    inside "the last 30 days", and a three-day session reads as one 5-hour
    spike. On 2026-09-25 that put the maintainer's month at $2,133 when the
    per-call figure was $654. The log is the fallback when no transcripts
    are on disk."""
    import time
    try:
        import usage_report as U
        recs = list(U.load_records(time.time() - days * 86400))
    except Exception:
        return [], 0
    pts = sorted((r["ts"], U.cost_of(r)) for r in recs)
    return pts, len({r["session"] for r in recs})


def peak_window(points):
    """Largest API-equivalent spend inside any rolling 5-hour window."""
    w = WINDOW_H * 3600
    best = run = 0.0
    j = 0
    for i, (t, c) in enumerate(points):
        run += c
        while points[j][0] < t - w:
            run -= points[j][1]
            j += 1
        best = max(best, run)
    return best


def top_price():
    return max(p for _, p in PLANS)


def decide(monthly, burst, pay=None, on_api=False):
    """The plan verdict from two numbers: API-equivalent use per month, and the
    busiest 5-hour window. Pure, so the web plan check (site/plan-check.js) can
    give the identical answer. → (recommendation, why, action)."""
    rec, why, action = None, None, None
    if on_api:
        # Case 3: they pay the API bill, so consumption IS the bill.
        #
        # Deliberately does NOT name a tier. Anthropic publishes plan limits per
        # 5-hour usage window, not as a dollar ceiling, so there is no honest
        # mapping from "$900/mo of consumption" to "this plan fits". An earlier
        # draft picked the cheapest plan cheaper than the spend and told a
        # $900/mo user to move to Pro at $20, which would rate-limit them on the
        # first afternoon. Name the saving, which is computable; leave the tier
        # to the limits page, which is not.
        top = max(p for _, p in PLANS)
        if monthly > top * STAY_MULTIPLE:
            rec = "Switch to a subscription"
            why = (f"You use ${monthly:,.0f}/mo at API rates, and individual plans cost "
                   f"tens to low hundreds a month.")
            action = (f"Pick the tier whose 5-hour limits cover your busiest window "
                      f"(${burst:,.0f}); Ultra has no 5-hour limit once Anthropic verifies "
                      f"the account, only a weekly one. Even the largest plan would keep "
                      f"roughly ${monthly - top:,.0f}/mo in your pocket at this volume.")
        elif monthly > top * 0.5:
            rec = "Compare plans against your busiest window"
            why = (f"${monthly:,.0f}/mo of consumption sits close to individual plan "
                   f"pricing, so it could go either way.")
            action = (f"Your peak is ${burst:,.0f} in a 5-hour window. If a plan's limits "
                      f"cover that, the plan wins; if you would be throttled, API is "
                      f"cheaper than the interruption.")
        else:
            rec = "Stay on the API"
            why = f"${monthly:,.0f}/mo of consumption is below what a subscription costs."
            action = "Pay-as-you-go is the right shape at this volume."
    elif pay is not None and pay > 0:
        ratio = monthly / pay
        if ratio >= STAY_MULTIPLE:
            rec = "Keep your plan"
            why = (f"${monthly:,.0f}/mo of API-equivalent consumption against ${pay:,.0f} paid "
                   f"is {ratio:.0f}x value.")
            action = "Nothing to change. Do not let anyone sell you an optimiser on this axis."
        elif ratio <= DOWNGRADE_UNDER:
            lower = [(n, p) for n, p in PLANS if p < pay]
            target = max(lower, key=lambda x: x[1])[0] if lower else "a lower tier"
            rec = "Consider downgrading"
            why = (f"You consume ${monthly:,.0f}/mo of API-equivalent value against ${pay:,.0f} "
                   f"paid: {ratio:.0%} of what you are buying.")
            action = (f"Look at {target}. First check your peak: ${burst:,.0f} in a 5-hour "
                      f"window. Plan limits bind on the window, not the month, so a light "
                      f"month with one heavy afternoon still needs the bigger plan.")
            if pay == top_price() and target != "a lower tier":
                # support.claude.com "What is the Ultra plan?" (checked 2026-12-26):
                # verified Ultra accounts have no 5-hour limit; every lower tier does.
                action += (f" Moving down from Ultra adds a 5-hour limit you may not have "
                           f"today, if your account is verified.")
        else:
            rec = "Your plan looks right"
            why = f"${monthly:,.0f}/mo consumed against ${pay:,.0f} paid ({ratio:.1f}x)."
            action = "No change worth making."
    else:
        rec = "Tell CTO what you pay"
        why = f"You consume ${monthly:,.0f}/mo of API-equivalent value."
        action = ("Say what you pay: `/token-coach:plan 100` with your monthly plan price, "
                  "or `/token-coach:plan api` if you pay per token (CLI: --pay N / --api). "
                  "Without it this cannot tell you whether you are overpaying, and "
                  "guessing your plan would be worse than asking.")

    return rec, why, action


def assess(days=30, pay=None, on_api=False):
    pts, n_sessions = usage_points(days)
    source = "transcripts"
    if n_sessions < 5:
        pts = history(days)
        n_sessions, source = len(pts), "session log"
    if n_sessions < 5:
        return {"status": "insufficient",
                "detail": f"{n_sessions} sessions in {days}d, need 5 before this means anything"}
    total = sum(c for _, c in pts)
    monthly = total * (30.0 / max(days, 1))
    burst = peak_window(pts)

    rec, why, action = decide(monthly, burst, pay, on_api)

    return {"status": "ok", "days": days, "sessions": n_sessions, "source": source,
            "monthly": round(monthly, 2), "burst": round(burst, 2),
            "pay": pay, "on_api": on_api,
            "recommendation": rec, "why": why, "action": action,
            "comparisons": [{"plan": n, "price": p,
                             "multiple": round(monthly / p, 1) if p else None}
                            for n, p in PLANS]}


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
GRN, AMB, COP = "\033[32m", "\033[33m", "\033[38;5;173m"


def main():
    args = sys.argv[1:]
    days, pay = 30, None
    if "--days" in args:
        try:
            days = int(args[args.index("--days") + 1])
        except (IndexError, ValueError):
            pass
    if "--pay" in args:
        try:
            pay = float(args[args.index("--pay") + 1])
        except (IndexError, ValueError):
            pass
    on_api = "--api" in args
    ask = None
    # `/token-coach:plan 100`, `... $20 a month`, `... I'm on the API`: plain words
    # from the command, so nobody has to know the flags.
    if "--from-text" in args:
        i = args.index("--from-text")
        text = " ".join(args[i + 1:]).lower()
        # "5x" and "20x" are plan tiers, not prices: "max 20x" once read as $20/mo
        m = re.search(r"\$?\s*(\d{1,5}(?:\.\d{1,2})?)(?!\s*x\b)", re.sub(r"\b\d+\s*x\b", " ", text))
        named = dict(PLANS)
        if re.search(r"\bapi\b|pay[- ]as[- ]you[- ]go|per token|console|usage credits", text):
            on_api = True
        elif m and pay is None:
            pay = float(m.group(1))
        elif pay is None and re.search(r"\bultra\b", text):
            pay = named["Ultra"]
        elif pay is None and re.search(r"\bmax\b", text):
            if re.search(r"\b20\s*x\b", text):
                ask = ("claude.com/pricing now lists Pro, Max ($100) and Ultra ($200), with no "
                       "Max 20x, so say what you pay: `/token-coach:plan 200` if that is $200 a month.")
            else:
                pay = named["Max"]
        elif pay is None and re.search(r"\bpro\b", text):
            pay = named["Pro"]
    if pay is not None and not (math.isfinite(pay) and 0 < pay <= 100_000):
        pay = None                       # inf, nan, 1e308 and negatives are not a price
    if ask and pay is None and not on_api:
        if "--json" in args:
            print(json.dumps({"status": "need_price", "detail": ask}, indent=2))
        else:
            print(f"\n  {ask}\n")
        return
    a = assess(days, pay, on_api)
    if "--json" in args:
        print(json.dumps(a, indent=2))
        return
    if a["status"] != "ok":
        print(f"\n  {a['detail']}\n")
        return
    print(f"\n  {BOLD}PLAN CHECK{RESET} {DIM}· last {a['days']} days · "
          f"{a['sessions']} sessions{RESET}\n")
    print(f"  API-equivalent consumed   ${a['monthly']:>10,.0f}/mo")
    print(f"  peak 5-hour window        ${a['burst']:>10,.0f}   {DIM}<- limits bind here{RESET}")
    print()
    for c in a["comparisons"]:
        mult = f"{c['multiple']}x value" if c["multiple"] else ""
        print(f"  {DIM}vs {c['plan']:<8} ${c['price']:>6,.0f}/mo   {mult}{RESET}")
    calm = ("keep", "stay", "looks right")
    tone = GRN if any(w in a["recommendation"].lower() for w in calm) else AMB
    print(f"\n  {tone}{BOLD}{a['recommendation']}{RESET}")
    print(f"  {a['why']}")
    print(f"  {COP}do:{RESET} {a['action']}")
    print(f"\n  {DIM}Plan prices from claude.com/pricing, checked {PRICES_CHECKED}. "
          f"`/token-coach:plan share` makes a card of this.{RESET}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  plan advisor unavailable ({e})")
    sys.exit(0)
