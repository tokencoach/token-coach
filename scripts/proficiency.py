#!/usr/bin/env python3
"""How much does this user already know?

Both kinds of user are underserved and they fail in OPPOSITE directions. A
beginner under-optimises: they do not know the technique exists. An expert
over-optimises: they know it exists, so they run it on a task too small to
justify it. Handing both the same output fails one of them.

So the surface has to differ — teaching for one, a verdict for the other — and
asking people to self-report is worthless (everyone says "intermediate").
It is measurable instead, from this machine's own history.

Scored only on signals that reflect a CHOICE. Cache read-share is deliberately
weighted near zero: it sits at 95% on this machine and on most others because
Claude Code caches automatically, so it measures the platform, not the person.
A score built from it would flatter everyone and rank nobody.

  proficiency.py [--days 30] [--json]
"""
import json
import os
import sys
import time
from datetime import datetime

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PREMIUM_AT = 5.0           # $/MTok input at or above which a model is premium
OVERRUN_AT = 0.85
MIN_SESSIONS = 5           # below this we refuse to score rather than guess

# band -> (floor, surface, one-line meaning)
BANDS = [
    (80, "expert",     "verdict",  "Knows the techniques. Needs to be told when NOT to bother."),
    (60, "proficient", "verdict",  "Comfortable. Wants the answer, not the lesson."),
    (35, "competent",  "teach",    "Knows some of it. Explanation still earns its tokens."),
    (0,  "learning",   "teach",    "Show the reasoning and the citation, not just the fix."),
]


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


def configured():
    """Did they set the tooling up, or just install it? Configuring a statusline
    is a small act of deliberate practice."""
    n = 0
    try:
        s = json.load(open(os.path.join(os.path.expanduser("~"), ".claude",
                                        "settings.json"), encoding="utf-8"))
        cmd = ((s.get("statusLine") or {}).get("command") or "")
        if "token-coach" in cmd or "statusline.py" in cmd:
            n += 1
    except (OSError, ValueError):
        pass
    try:
        cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
        if cfg.get("nudge") is not False:
            n += 1
    except (OSError, ValueError):
        n += 1                    # advisor on by default
    return n


def assess(days=30):
    from usage_report import price_for
    hist = history(days)
    if len(hist) < MIN_SESSIONS:
        return {"status": "insufficient",
                "detail": f"{len(hist)} sessions in {days}d — need {MIN_SESSIONS} "
                          f"before a score means anything"}

    n = len(hist)
    # 1. Deliberate model routing: switching models inside a session is a choice
    #    nobody makes by accident.
    multi = sum(1 for e in hist if len(e.get("models") or {}) > 1) / n

    # 2. Delegation to cheap models: the clearest single marker of someone who
    #    thinks about cost per task rather than reaching for the best model.
    spend = sum(float(e.get("cost") or 0) for e in hist)
    cheap = sum(c for e in hist for m, c in (e.get("models") or {}).items()
                if price_for(m)[0] < PREMIUM_AT)
    cheap_share = (cheap / spend) if spend else 0.0

    # 3. Context discipline: not running sessions into the wall.
    over = sum(1 for e in hist
               if float(e.get("end_context") or 0) / float(e.get("window") or 200_000)
               >= OVERRUN_AT) / n

    # 4. Tooling actually configured.
    cfg = configured() / 2.0

    signals = [
        ("model routing", multi, 30,
         f"{multi*100:.0f}% of sessions use more than one model"),
        ("cheap delegation", min(1.0, cheap_share / 0.4), 30,
         f"{cheap_share*100:.0f}% of spend on non-premium models"),
        ("context discipline", max(0.0, 1 - over / 0.3), 25,
         f"{over*100:.0f}% of sessions ran past {OVERRUN_AT*100:.0f}% of the window"),
        ("tooling configured", cfg, 15,
         f"{int(cfg*2)}/2 of statusline and advisor set up"),
    ]
    score = sum(v * w for _, v, w, _ in signals)
    band, surface, meaning = next((b, s, m) for f, b, s, m in BANDS if score >= f)

    return {"status": "ok", "days": days, "sessions": n, "score": round(score, 1),
            "band": band, "surface": surface, "meaning": meaning,
            "signals": [{"name": k, "value": round(v, 3), "weight": w, "detail": d}
                        for k, v, w, d in signals]}


def surface(days=30, default="teach"):
    """The one thing other modules need. Never raises."""
    try:
        a = assess(days)
        return a["surface"] if a.get("status") == "ok" else default
    except Exception:
        return default


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
COP, GRN = "\033[38;5;173m", "\033[32m"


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
    bar_w = 24
    filled = int(a["score"] / 100 * bar_w)
    print(f"\n  CTO PROFICIENCY {DIM}· last {a['days']} days · {a['sessions']} sessions{RESET}\n")
    print(f"  {COP}{'█'*filled}{DIM}{'░'*(bar_w-filled)}{RESET}  "
          f"{BOLD}{a['band']}{RESET} {DIM}({a['score']:.0f}/100){RESET}")
    print(f"  {DIM}{a['meaning']}{RESET}\n")
    for s in a["signals"]:
        got = s["value"] * s["weight"]
        print(f"  {s['name']:<20}{DIM}{got:>5.1f}/{s['weight']:<4}{RESET}"
              f"{DIM}{s['detail']}{RESET}")
    print(f"\n  {DIM}Surface selected: {RESET}{a['surface']}"
          f"{DIM} — {'terse verdicts, no lesson' if a['surface']=='verdict' else 'explanation and citation included'}{RESET}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  proficiency unavailable ({e})")
    sys.exit(0)
