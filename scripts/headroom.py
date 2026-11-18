#!/usr/bin/env python3
"""Is there anything here worth buying?

The ICP for a cost optimiser is not "big Claude bill". It is "big Claude bill
WITH room left to improve". Those are different populations, and selling to the
first one means selling to people we cannot demonstrably help — which shows up
later as a refund, a bad review, and a ledger that grades zero.

Headroom is readable from local transcripts in the first session, for free,
before anyone pays anything. So the free tier is a qualifier, not just a trial.

The most valuable output of this script is the one that costs us a sale:
telling someone they are already efficient and should not subscribe.

  headroom.py [--days 30] [--json]
"""
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
sys.path.insert(0, HERE)

from usage_report import PRICES, DEFAULT_PRICE, price_for   # noqa: E402

CACHE_TARGET = 0.90        # above this, cache advice has nothing left to give
OVERRUN_TARGET = 0.10      # share of sessions ending >=85% of window
OVERRUN_AT = 0.85
PREMIUM_AT = 5.0           # $/MTok input at or above which a model is premium
WRITE_MULT, READ_MULT = 1.25, 0.10    # conservative: 5-minute cache write

# A month of savings has to clear both bars to be worth a subscription: enough
# absolute money to notice, and enough of the bill to feel like a result.
QUALIFY_USD, QUALIFY_SHARE = 10.0, 0.05

NONE, LITTLE, ROOM, EXPOSURE = "NONE", "LITTLE", "ROOM", "EXPOSURE"


def history(days):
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
                    if datetime.fromisoformat(d.get("logged_at", "")).timestamp() >= cut:
                        out.append(d)
                except ValueError:
                    continue
    except OSError:
        pass
    # A session is logged again every time it ends, including after each resume,
    # and each line carries the session's cumulative cost. Keep the last line per
    # session: summing them all overstated spend about 6x (2026-09-25).
    last = {}
    for d in out:
        last[d.get("session_id") or d.get("logged_at")] = d
    return list(last.values())


def blended_price(hist):
    num = den = 0.0
    for e in hist:
        for m, c in (e.get("models") or {}).items():
            num += price_for(m)[0] * c
            den += c
    return (num / den) if den else DEFAULT_PRICE[0]


def fixed_overhead_tokens():
    """Tokens re-sent at the top of every session: CLAUDE.md, MCP tool schemas,
    hook definitions. Imported rather than re-implemented so the two commands
    can never disagree about what counts."""
    try:
        import context_audit as C
    except Exception:
        return None, "context audit unavailable"
    tot, parts = 0, []
    try:
        for path in (os.path.join(os.getcwd(), "CLAUDE.md"),
                     os.path.join(os.path.expanduser("~"), ".claude", "CLAUDE.md")):
            if os.path.exists(path):
                n = C.est_tokens(C.fsize(path))
                tot += n
                parts.append(f"CLAUDE.md {n // 1000}k" if n >= 1000 else f"CLAUDE.md {n}")
        servers = C.mcp_servers()
        if servers:
            # No token charge for MCP here, deliberately. Tool definitions are
            # deferred by default — only names and server instructions load until
            # Claude actually uses a tool — so the old flat ~1.5k/server estimate
            # billed the user for context they were not carrying. What a server
            # really costs depends on which tools get used in the session, which
            # is not knowable from disk. /context reports the live figure.
            parts.append(f"{len(servers)} MCP servers (deferred; see /context)")
    except Exception as e:
        return None, f"context audit failed ({e})"
    return tot, ", ".join(parts) or "nothing fixed detected"


def assess(days=30):
    hist = history(days)
    if not hist:
        return {"status": "no data",
                "detail": "no sessions logged yet — run a session, then check again"}

    spend = sum(float(e.get("cost") or 0) for e in hist)
    prompt = sum(int(e.get("prompt") or 0) for e in hist)
    calls = sum(int(e.get("calls") or 0) for e in hist)
    p_in = blended_price(hist)
    scale = 30.0 / max(days, 1)          # normalise everything to a month

    axes = []

    # ---- cache warmth: the one axis with a clean, exact mechanism ----
    warm = ([float(e.get("read_share") or 0) for e in hist])
    warm = sum(warm) / len(warm) if warm else 0.0
    if warm >= CACHE_TARGET:
        axes.append({"axis": "cache warmth", "now": f"{warm*100:.0f}%",
                     "target": f"{CACHE_TARGET*100:.0f}%", "verdict": NONE,
                     "usd": 0.0, "note": "already at or above target"})
    else:
        gap_tokens = prompt * (CACHE_TARGET - warm)
        usd = gap_tokens * (WRITE_MULT - READ_MULT) * p_in / 1e6 * scale
        axes.append({"axis": "cache warmth", "now": f"{warm*100:.0f}%",
                     "target": f"{CACHE_TARGET*100:.0f}%",
                     "verdict": ROOM if usd >= QUALIFY_USD else LITTLE,
                     "usd": usd,
                     "note": f"{gap_tokens/1e6:.1f}M tokens/mo paying write instead of read"})

    # ---- cold resumes: a high read share hides them, because one full re-read
    # is small beside thousands of cached turns, yet each is the dearest request
    # of its session. Exposure, not a claim: how much is avoidable depends on
    # whether the old context was still needed, which we cannot see.
    try:
        import cache_report
        cr = cache_report.analyse(days)
        idle = cr["causes"]["idle"]
        if idle["n"]:
            axes.append({"axis": "cold resumes", "now": f"{idle['n']} in {days} days",
                         "target": "as few as useful",
                         "verdict": EXPOSURE if idle["usd"] * scale >= QUALIFY_USD else LITTLE,
                         "usd": None,
                         "note": f"{idle['tokens']/1e6:.1f}M tokens re-read after the cache expired "
                                 f"(${idle['usd']*scale:,.0f}/mo at list prices); a handoff note "
                                 f"and /clear before a long break avoids most of it"})
    except Exception:
        pass

    # ---- session overrun: no dollar claim, same reason as the ROI ledger ----
    over = [e for e in hist
            if float(e.get("end_context") or 0) / float(e.get("window") or 200_000)
            >= OVERRUN_AT]
    rate = len(over) / len(hist)
    axes.append({"axis": "session overrun", "now": f"{rate*100:.0f}% of sessions",
                 "target": f"<{OVERRUN_TARGET*100:.0f}%",
                 "verdict": ROOM if rate > OVERRUN_TARGET else NONE, "usd": None,
                 "note": f"{len(over)} of {len(hist)} sessions ran past "
                         f"{OVERRUN_AT*100:.0f}% of the window"})

    # ---- premium mix: exposure, never a claim ----
    prem = sum(c for e in hist for m, c in (e.get("models") or {}).items()
               if price_for(m)[0] >= PREMIUM_AT)
    share = prem / spend if spend else 0.0
    axes.append({"axis": "premium mix", "now": f"{share*100:.0f}% of spend",
                 "target": "task-dependent", "verdict": EXPOSURE if share > 0.3 else NONE,
                 "usd": None,
                 "note": f"${prem*scale:,.0f}/mo flows through premium models; how much "
                         f"could drop a tier depends on the work, which we cannot see"})

    # ---- fixed overhead: paid at least once per session ----
    fixed, detail = fixed_overhead_tokens()
    if fixed is None:
        axes.append({"axis": "fixed overhead", "now": "?", "target": "—",
                     "verdict": NONE, "usd": None, "note": detail})
    else:
        usd = fixed * len(hist) * WRITE_MULT * p_in / 1e6 * scale
        axes.append({"axis": "fixed overhead",
                     "now": f"{fixed/1000:.1f}k/session", "target": "as low as useful",
                     "verdict": ROOM if usd >= QUALIFY_USD else (LITTLE if usd > 0 else NONE),
                     "usd": usd, "note": detail})

    recoverable = sum(a["usd"] for a in axes if a["usd"])
    monthly_spend = spend * scale
    share_of_bill = recoverable / monthly_spend if monthly_spend else 0.0

    if recoverable >= QUALIFY_USD and share_of_bill >= QUALIFY_SHARE:
        verdict, line = "QUALIFIED", (
            f"About ${recoverable:,.0f}/mo looks recoverable on the axes we can "
            f"model — {share_of_bill*100:.0f}% of ${monthly_spend:,.0f}/mo of usage.")
    elif recoverable > 0 or any(a["verdict"] in (ROOM, EXPOSURE) for a in axes):
        verdict, line = "MARGINAL", (
            f"Only ${recoverable:,.0f}/mo is cleanly modellable against a "
            f"${monthly_spend:,.0f}/mo of usage. Some axes show exposure but not a "
            f"provable saving.")
    else:
        verdict, line = "ALREADY EFFICIENT", (
            f"Nothing meaningful is recoverable on the axes we can measure. "
            f"CTO would not pay for itself here.")

    return {"status": "ok", "days": days, "sessions": len(hist),
            "monthly_spend": monthly_spend, "recoverable": recoverable,
            "share_of_bill": share_of_bill, "verdict": verdict, "line": line,
            "axes": axes, "calls": calls}


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
GRN, AMB, RED, COP = "\033[32m", "\033[33m", "\033[31m", "\033[38;5;173m"
COLOR = {NONE: DIM, LITTLE: DIM, ROOM: GRN, EXPOSURE: AMB}


def main():
    days = 30
    args = sys.argv[1:]
    if "--days" in args:
        try:
            days = int(args[args.index("--days") + 1])
        except (IndexError, ValueError):
            pass
    a = assess(days)
    if "--json" in args:
        print(json.dumps(a, indent=2))
        return
    if a["status"] != "ok":
        print(f"\n  {a['detail']}\n")
        return

    print(f"\n  CTO HEADROOM {DIM}· last {a['days']} days · {a['sessions']} sessions "
          f"· ${a['monthly_spend']:,.0f}/mo{RESET}\n")
    print(f"  {DIM}{'axis':<18}{'now':<18}{'target':<18}{'verdict':<10}"
          f"recoverable{RESET}")
    for x in a["axes"]:
        usd = f"${x['usd']:,.0f}/mo" if x["usd"] else ("—" if x["usd"] is None else "$0")
        c = COLOR.get(x["verdict"], DIM)
        print(f"  {x['axis']:<18}{x['now']:<18}{x['target']:<18}"
              f"{c}{x['verdict']:<10}{RESET}{usd}")
        print(f"  {DIM}{'':<18}{x['note']}{RESET}")

    mark = {"QUALIFIED": GRN, "MARGINAL": AMB, "ALREADY EFFICIENT": DIM}[a["verdict"]]
    print(f"\n  {mark}{BOLD}{a['verdict']}{RESET}  {a['line']}")
    if a["verdict"] == "ALREADY EFFICIENT":
        print(f"  {DIM}Keep the free measurement. Do not subscribe — on this data "
              f"the paid tier would cost you more than it saves.{RESET}")
    elif a["verdict"] == "MARGINAL":
        print(f"  {DIM}Worth the free tier. Only subscribe once a graded "
              f"recommendation has actually landed: check `/token-coach:cto did it pay off`.{RESET}")
    print()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  headroom unavailable ({e})")
    sys.exit(0)
