#!/usr/bin/env python3
"""Where is this user on the journey, and what is the single next thing?

The plugin has 22 commands. Nobody adopts 22 of anything. What people do is
move through stages — install, see a number, find the leak, act, see proof,
settle into habit — and at every stage exactly one action matters. This module
works out which stage someone is in from their own local data and names that
one action.

It is the spine three surfaces share, so they can never disagree:
  * /token-coach:cto      — the front door
  * the first-run welcome — stage 0's one action
  * the upgrade prompt    — which quotes the user's own proven number

  journey.py [--json]
"""
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
sys.path.insert(0, HERE)

DAY = 86400
HABIT_DAYS = 14          # using it this long is a habit, not a trial
ADVOCATE_DAYS = 30       # enough history for a defensible public number

# stage key -> (ordinal, label, the one action, the command that does it)
STAGES = {
    "cold":      (0, "Not measured yet",
                  "Nothing to set up: use Claude Code as usual, and CTO measures each "
                  "session when it ends.",
                  "/token-coach:settings"),
    "measured":  (1, "Measuring",
                  "See what you actually spend, and where it went.",
                  "/token-coach:cto spend"),
    "diagnosed": (2, "Diagnosed",
                  "Find the fixed overhead you pay on every single session.",
                  "/token-coach:cto what's loaded"),
    "advised":   (3, "Advice pending",
                  "Act on the open recommendation — nothing can be proven until you do.",
                  "/token-coach:cto"),
    "proven":    (4, "Proven",
                  "See the verified dollars, netted against what CTO itself cost.",
                  "/token-coach:cto did it pay off"),
    "habit":     (5, "Habit",
                  "Check the next task before you spend on it.",
                  "/token-coach:task <your next task>"),
    "advocate":  (6, "Advocate",
                  "You have a month of defensible numbers — worth sharing.",
                  "/token-coach:cto receipt"),
}


def jload(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsonl(name):
    out = []
    try:
        with open(os.path.join(BASE, name), encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def session_ts(e):
    try:
        return datetime.fromisoformat(e.get("logged_at", "")).timestamp()
    except ValueError:
        return 0.0


def statusline_installed():
    s = jload(os.path.join(os.path.expanduser("~"), ".claude", "settings.json"), {})
    cmd = ((s.get("statusLine") or {}).get("command") or "")
    return "token-coach" in cmd or "statusline.py" in cmd


def sessions_once(rows):
    # A session is logged again every time it ends, including after each resume,
    # and each line carries the session's cumulative cost. Keep the last line per
    # session: summing them all overstated spend about 6x (2026-09-25).
    last = {}
    for e in rows:
        last[e.get("session_id") or e.get("logged_at")] = e
    return list(last.values())


def facts():
    hist = sessions_once(jsonl("history.jsonl"))
    led = [r for r in jsonl("ledger.jsonl") if r.get("arm") != "held"]
    stamps = sorted(t for t in (session_ts(e) for e in hist) if t)
    now = time.time()
    return {
        "sessions": len(hist),
        "span_days": (stamps[-1] - stamps[0]) / DAY if len(stamps) > 1 else 0.0,
        "days_since_first": (now - stamps[0]) / DAY if stamps else 0.0,
        "first_ts": stamps[0] if stamps else None,
        "spend": sum(float(e.get("cost") or 0) for e in hist),
        "recommendations": len(led),
        "profiled": os.path.exists(os.path.join(BASE, "profile.json")),
        "statusline": statusline_installed(),
        "advisor_on": jload(os.path.join(BASE, "config.json"), {}).get("nudge") is not False,
    }


def proof():
    """First recommendation that produced a material, graded result.

    Imported lazily and defensively: the journey must still render if the
    ledger cannot grade, because a broken proof step is exactly the moment a
    user most needs to be told what to do next.
    """
    try:
        import roi_ledger as R
        hist, led = R.load_history(), R.load_ledger()
    except Exception:
        return {"any": False, "error": True, "first_ts": None, "n": 0}
    n, first = 0, None
    for rec in led:
        try:
            g = R.grade(rec, hist)
        except Exception:
            continue
        if g.get("status") == "graded" and g.get("material") and (g.get("moved") or 0) > 0:
            n += 1
            if first is None:
                first = rec.get("ts")
    return {"any": n > 0, "error": False, "first_ts": first, "n": n}


def stage_of(f, p):
    if not f["sessions"]:
        return "cold"
    if p["any"]:
        if f["days_since_first"] >= ADVOCATE_DAYS:
            return "advocate"
        if f["days_since_first"] >= HABIT_DAYS:
            return "habit"
        return "proven"
    if f["recommendations"]:
        return "advised"
    if f["profiled"] or f["sessions"] >= 3:
        return "diagnosed"
    return "measured"


def assess():
    f, p = facts(), proof()
    key = stage_of(f, p)
    ordinal, label, action, cmd = STAGES[key]

    ttfd = None       # time to first verified dollar, in days — the leading
    if p["first_ts"] and f["first_ts"]:   # indicator for whether anyone converts
        ttfd = max(0.0, (p["first_ts"] - f["first_ts"]) / DAY)

    # Headroom answers a question the stage cannot: not "where are you", but
    # "is there anything here worth paying for". A user at stage 5 with no
    # headroom should be told to stay on the free tier.
    head = None
    try:
        import headroom as H
        h = H.assess(30)
        if h.get("status") == "ok":
            head = {"verdict": h["verdict"], "recoverable": h["recoverable"],
                    "share": h["share_of_bill"], "line": h["line"]}
    except Exception:
        pass

    prof_band = None
    try:
        import proficiency as PR
        pa = PR.assess(30)
        if pa.get("status") == "ok":
            prof_band = {"band": pa["band"], "score": pa["score"],
                         "surface": pa["surface"]}
    except Exception:
        pass

    # Time to first delight: install -> the first moment a CTO surface gave this
    # user something specific about themselves. Measured from the first logged
    # session to the first instrumented feature invocation, because that is the
    # first output they could have reacted to. Deliberately earlier and coarser
    # than time-to-first-verified-dollar: delight precedes proof, and a product
    # nobody finds useful in week one is never around for the proof in week six.
    ttfdelight = None
    ttfdelight_note = None
    try:
        first_use = None
        with open(os.path.join(BASE, "usage.jsonl"), encoding="utf-8",
                  errors="replace") as uf:
            for line in uf:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("feature") and r.get("feature") != "hook":
                    first_use = float(r.get("ts") or 0)
                    break
        if first_use and f["first_ts"]:
            # Guard against an instrumentation artifact. usage.jsonl logging
            # arrived well after history.jsonl did, so for anyone who installed
            # before it existed, "first instrumented use" is really "the day we
            # started logging" and the number measures our release history
            # rather than their experience. If many sessions predate the first
            # logged use, the metric is unreliable and saying so beats printing
            # a confident 42 days that means nothing.
            prior = sum(1 for e in sessions_once(jsonl("history.jsonl"))
                        if 0 < session_ts(e) < first_use)
            if prior > 10:
                ttfdelight = None
                ttfdelight_note = (f"unmeasurable here: {prior} sessions predate "
                                   f"usage logging, so the gap is our release "
                                   f"history, not your experience")
            else:
                ttfdelight = max(0.0, (first_use - f["first_ts"]) / DAY)
    except OSError:
        pass

    blockers = []
    if not f["statusline"]:
        blockers.append(("statusline not installed",
                         "a live view of context and cost at the bottom of the screen",
                         "/token-coach:settings statusline"))
    if not f["advisor_on"]:
        blockers.append(("advisor is off",
                         "CTO can't suggest anything while it is off, so there is nothing to grade",
                         "/token-coach:settings on"))
    if key == "advised" and f["recommendations"] >= 3 and not p["any"]:
        blockers.append(("no suggestion has clearly paid off yet",
                         "see which ones were tried and how each turned out",
                         "/token-coach:cto did it pay off"))
    return {"stage": key, "ordinal": ordinal, "label": label,
            "action": action, "command": cmd, "facts": f, "proof": p,
            "ttfd_days": ttfd, "ttfdelight_days": ttfdelight,
            "ttfdelight_note": ttfdelight_note,
            "blockers": blockers, "headroom": head,
            "proficiency": prof_band}


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
COP, GRN, AMB = "\033[38;5;173m", "\033[32m", "\033[33m"


def main():
    a = assess()
    if "--json" in sys.argv[1:]:
        print(json.dumps(a, indent=2, default=str))
        return
    f = a["facts"]
    n = len(STAGES) - 1
    track = "".join(f"{COP}●{RESET}" if i <= a["ordinal"] else f"{DIM}·{RESET}"
                    for i in range(n + 1))

    print(f"\n  {track}  {BOLD}{a['label']}{RESET} {DIM}(stage {a['ordinal']}/{n}){RESET}\n")
    print(f"  {DIM}{f['sessions']} sessions · ${f['spend']:,.2f} tracked · "
          f"{f['recommendations']} recommendations · {a['proof']['n']} proven{RESET}")
    if a.get("ttfdelight_days") is not None:
        print(f"  {DIM}time to first delight: {a['ttfdelight_days']:.1f} days "
              f"(install to first personalised finding){RESET}")
    elif a.get("ttfdelight_note"):
        print(f"  {DIM}time to first delight: {a['ttfdelight_note']}{RESET}")
    if a["ttfd_days"] is not None:
        print(f"  {DIM}time to first verified dollar: {a['ttfd_days']:.1f} days{RESET}")
    elif a["proof"]["error"]:
        print(f"  {DIM}proof unavailable — the ledger could not grade{RESET}")

    h = a.get("headroom")
    if h:
        tone = {"QUALIFIED": GRN, "MARGINAL": AMB}.get(h["verdict"], DIM)
        pct = h["share"] * 100
        pct_s = f"{pct:.1f}%" if pct >= 0.1 else "<0.1%"
        amt = (f"${h['recoverable']:,.0f}/mo modellable ({pct_s} of your usage)"
               if h["recoverable"] else "nothing cleanly modellable")
        print(f"  {DIM}headroom:{RESET} {tone}{h['verdict']}{RESET} {DIM}— {amt}{RESET}")

    pb = a.get("proficiency")
    if pb:
        print(f"  {DIM}proficiency:{RESET} {pb['band']} {DIM}({pb['score']:.0f}/100) — "
              f"coaching set to {pb['surface']}{RESET}")

    print(f"\n  {BOLD}Next{RESET}  {a['action']}")
    print(f"        {COP}{a['command']}{RESET}\n")

    if h and h["verdict"] == "ALREADY EFFICIENT":
        print(f"  {DIM}There is no paid tier worth selling you on this data. "
              f"Stay on the free measurement.{RESET}\n")

    for name, why, cmd in a["blockers"]:
        print(f"  {COP}·{RESET} {name} {DIM}({why}){RESET}  {COP}{cmd}{RESET}")
    if a["blockers"]:
        print()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  journey unavailable ({e})")
    sys.exit(0)
