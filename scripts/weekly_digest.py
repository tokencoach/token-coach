#!/usr/bin/env python3
"""The weekly digest: one headline, one action, then the numbers.

Built against three rules.

**Functionally valuable.** A percentage with no cause is trivia. `/usage` already
gives this week's live figures and gives them better, so the only thing worth
mailing is what it cannot do: decompose the week-over-week change into VOLUME
(more work) versus EFFICIENCY (worse work). Those two call for opposite
responses and a single percentage hides which one happened.

**Fast.** One headline that carries the week, one action, and the table
underneath for anyone who wants it. The reader should be able to stop after
line one.

**Cheap.** The script emits the finished text. The command relays it verbatim
rather than paying a model to reformat a table on every scheduled firing, which
is precisely the waste this product exists to find.

Usage: weekly_digest.py [--json]
"""
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from usage_report import load_records, cost_of, Agg, usd, short_project
from roi_ledger import load_ledger, load_history, summarize, cto_cost

DAYS = 7
CACHE_HEALTHY = 0.70
MATERIAL_MOVE = 0.15      # below this the week-over-week move is not worth a headline
# An efficiency shift worth this share of the delta gets named even when volume
# is the larger half. An earlier draft said "volume, not waste, nothing to fix"
# while a third of the rise came from efficiency, which is how a digest teaches
# someone to ignore it.
EFF_WORTH_NAMING = 0.25
PER_CALL_MOVE = 0.20      # a 20% move in cost per call is named even when the total is flat
EFF_FLOOR = 5.0           # ...if it is worth at least this many dollars (and 10% of the week)


def two_weeks():
    now = datetime.now()
    since = (now - timedelta(days=DAYS)).timestamp()
    prev_since = (now - timedelta(days=DAYS * 2)).timestamp()
    from usage_report import price_for
    this_a, last_a = Agg(), Agg()
    projects = {}
    prem = {"this": 0.0, "last": 0.0}
    tot = {"this": 0.0, "last": 0.0}
    for r in load_records(prev_since):
        c = cost_of(r)
        bucket = "this" if r["ts"] >= since else "last"
        tot[bucket] += c
        if price_for(r["model"])[0] >= 5.0:
            prem[bucket] += c
        if bucket == "this":
            this_a.add(r, c)
            projects[r["project"]] = projects.get(r["project"], 0.0) + c
        else:
            last_a.add(r, c)
    top = max(projects.items(), key=lambda kv: kv[1]) if projects else None
    mix = {k: (prem[k] / tot[k]) if tot[k] else 0.0 for k in ("this", "last")}
    return this_a, last_a, top, mix


def decompose(this_a, last_a):
    """Split the cost change into volume and efficiency. Exact, no residual:

        d      = c_t*n_t - c_l*n_l
        volume = (n_t - n_l) * c_l          more calls at the old unit cost
        effic  = (c_t - c_l) * n_t          unit cost change at the new volume
        volume + effic == d                 algebraically, always

    Reported separately because they demand opposite responses: volume is usually
    fine (more work got done), efficiency is usually a leak.
    """
    n_t, n_l = this_a.calls, last_a.calls
    if not n_l or not n_t:
        return None
    c_t, c_l = this_a.cost / n_t, last_a.cost / n_l
    return {"delta": this_a.cost - last_a.cost,
            "volume": (n_t - n_l) * c_l,
            "efficiency": (c_t - c_l) * n_t,
            "per_call_before": c_l, "per_call_after": c_t}


def why_efficiency(mix, this_a, last_a):
    """Name the cause of a unit-cost move, or admit we cannot."""
    d_mix = mix["this"] - mix["last"]
    d_cache = this_a.read_share - last_a.read_share
    if abs(d_mix) >= 0.10:
        return (f"more work moved {'onto' if d_mix > 0 else 'off'} premium models "
                f"({mix['last']*100:.0f}% to {mix['this']*100:.0f}% of spend)")
    if abs(d_cache) >= 0.05:
        return (f"cache read share moved {last_a.read_share*100:.0f}% to "
                f"{this_a.read_share*100:.0f}%")
    # The third cause: each call carries more (or less) context. Same models,
    # same cache rate, but every turn re-sends a bigger conversation.
    if this_a.calls and last_a.calls and last_a.prompt:
        a_now, a_then = this_a.prompt / this_a.calls, last_a.prompt / last_a.calls
        if a_then and abs(a_now - a_then) / a_then >= 0.20:
            return (f"each call carried {'more' if a_now > a_then else 'less'} context "
                    f"({a_then/1000:.0f}k to {a_now/1000:.0f}k tokens)")
    return None


def fix_for(cause, worse):
    """The action that matches a known cause, so the digest never says 'check
    what changed' when it already knows what changed."""
    if not worse:
        return "Whatever you changed, keep doing it."
    if cause and "context" in cause:
        return ("Start unrelated work in a fresh session: /token-coach:handoff, then "
                "/clear. A long thread re-sends all of itself on every turn.")
    if cause and "premium" in cause:
        return ("For routine steps, a lighter model does the same job: "
                "`/token-coach:task <the task>` says when.")
    if cause and "cache" in cause:
        return ("Replies inside the cache lifetime keep it cheap, and "
                "`claude --continue` picks a session back up after a break.")
    return "/token-coach:cto reads the current session and names the cause."


def went_right(this_a, last_a):
    """What went well this week, from the numbers, never invented. The digest
    ends here on purpose: the end of a report colours the memory of all of it."""
    good = []
    if this_a.read_share >= 0.90:
        good.append(f"your cache stayed warm ({this_a.read_share*100:.0f}% of prompt tokens "
                    f"served from it)")
    if last_a.cost > 0.01 and this_a.cost < last_a.cost * 0.95:
        good.append(f"spend came down {100*(1 - this_a.cost/last_a.cost):.0f}% on last week")
    if this_a.side_cost and this_a.cost and this_a.side_cost / this_a.cost >= 0.05:
        good.append("subagents kept bulky work out of your main thread")
    return "; ".join(good)


def headline(this_a, last_a, dec, wins, lo, hi, mix):
    """→ (line, action). One thing only; the rest lives in the table."""
    if hi > 0:
        return (f"CTO verified ${lo:,.2f}"
                + (f" to ${hi:,.2f}" if hi - lo > 0.005 else "")
                + f" of savings from {wins} graded recommendation(s) this week.",
                "Nothing to do. `/token-coach:cto did it pay off` shows which advice earned it.")

    warm = this_a.read_share
    if warm < CACHE_HEALTHY and this_a.prompt:
        return (f"This week {warm*100:.0f}% of prompt tokens came from cache, below the "
                f"usual 70% or more, so more of each conversation was paid at full price.",
                "Replies inside the cache lifetime keep it cheap (an hour on a Pro/Max plan, "
                "five minutes on an API key), and `claude --continue` picks a session back up.")

    if dec and last_a.cost > 0.01:
        pct = (this_a.cost - last_a.cost) / last_a.cost
        if abs(pct) >= MATERIAL_MOVE:
            eff, vol = dec["efficiency"], dec["volume"]
            direction = "rose" if pct > 0 else "fell"
            cause = why_efficiency(mix, this_a, last_a)
            eff_share = abs(eff) / abs(dec["delta"]) if dec["delta"] else 0.0
            if abs(eff) > abs(vol):
                worse = eff > 0
                tail = f", because {cause}" if cause else ""
                return (f"This week came to {usd(this_a.cost)} ({direction} "
                        f"{usd(abs(dec['delta']))}), from {'pricier' if worse else 'cheaper'} "
                        f"calls rather than more work: ${dec['per_call_before']:.3f} to "
                        f"${dec['per_call_after']:.3f} each{tail}.",
                        fix_for(cause, worse))
            # Volume dominates, but do not wave away a material efficiency share.
            calls_d = abs(this_a.calls - last_a.calls)
            more = "more" if this_a.calls > last_a.calls else "fewer"
            if eff_share >= EFF_WORTH_NAMING and eff > 0:
                tail = f": {cause}" if cause else ""
                return (f"This week came to {usd(this_a.cost)} ({direction} "
                        f"{usd(abs(dec['delta']))}), mostly from more work ({calls_d:,} {more} "
                        f"calls), with {usd(eff)} from pricier calls{tail}.",
                        f"The extra work is fine. For the {usd(eff)}: {fix_for(cause, True)}")
            return (f"This week came to {usd(this_a.cost)} ({direction} "
                    f"{usd(abs(dec['delta']))}), and it was the amount of work, not how it "
                    f"was done: {calls_d:,} {more} calls at about the same cost each.",
                    "Nothing to fix. This is more work done, not worse work.")

    # A flat total can hide a real change: fewer calls at a higher price per call
    # nets out to "quiet". On 2026-09-25 this printed "Quiet week" while each
    # call cost 34% more, because the drop in calls absorbed it. Name the
    # per-call move on its own when it is large and worth real money.
    if dec and last_a.cost > 0.01 and dec.get("per_call_before"):
        pc = (dec["per_call_after"] - dec["per_call_before"]) / dec["per_call_before"]
        eff = dec["efficiency"]
        if abs(pc) >= PER_CALL_MOVE and abs(eff) >= max(EFF_FLOOR, 0.10 * this_a.cost):
            cause = why_efficiency(mix, this_a, last_a)
            tail = f", because {cause}" if cause else ""
            worse = pc > 0
            move = (this_a.cost - last_a.cost) / last_a.cost * 100
            return (f"This week came to {usd(this_a.cost)}, close to last week ({move:+.0f}%), "
                    f"but each call cost {abs(pc)*100:.0f}% {'more' if worse else 'less'} "
                    f"(${dec['per_call_before']:.3f} to ${dec['per_call_after']:.3f}){tail}.",
                    fix_for(cause, worse))

    return (f"A calm week: {usd(this_a.cost)} across {this_a.calls:,} calls, with nothing "
            f"that needs your attention.", "Nothing to do.")


def redo_line():
    """Redos this week against last week, from the counts the live advisor keeps
    (scripts/rework.py). None until there are enough prompts to say anything."""
    try:
        import rework
        r7, p7 = rework.rate(7)
        r14, p14 = rework.rate(14)
    except Exception:
        return None
    if p7 < 20:
        return None
    now = f"{r7 / p7 * 100:>9.0f}%   {r7} of {p7:,} prompts redid the last answer"
    pl, rl = p14 - p7, r14 - r7
    if pl >= 20:
        now += f" (prior week {rl / pl * 100:.0f}%)"
    return now


def build():
    this_a, last_a, top, mix = two_weeks()
    if this_a.calls == 0:
        return {"empty": True, "text": f"CTO WEEKLY · {datetime.now():%d %b %Y}\n\n"
                                       f"  No usage in the last 7 days. Nothing to report."}
    dec = decompose(this_a, last_a)
    recs = [r for r in load_ledger()
            if r.get("ts", 0) >= (datetime.now() - timedelta(days=DAYS)).timestamp()]
    graded, wins, lo, hi = summarize(recs, load_history())
    own, _ = cto_cost(DAYS)
    line, action = headline(this_a, last_a, dec, wins, lo, hi, mix)
    good = went_right(this_a, last_a)

    L = [f"CTO WEEKLY · {datetime.now():%d %b %Y}", "", f"  {line}", f"  do: {action}", ""]
    try:
        import units
        note, spend_word = units.report_note(), ("spend" if units.pays_per_token() else "usage")
    except Exception:
        note, spend_word = "", "spend"
    if note:
        L[1:1] = [f"  {note}"]
    L.append("  THE WEEK")
    trend = ""
    if last_a.cost > 0.01:
        trend = f"   {(this_a.cost - last_a.cost) / last_a.cost * 100:+.0f}% vs prior week"
    L.append(f"    {spend_word:<12} {usd(this_a.cost):>10}   {this_a.calls:,} calls{trend}")
    if dec:
        L.append(f"    of which     {usd(dec['volume']):>10}   volume  ·  "
                 f"{usd(dec['efficiency'])} efficiency")
    L.append(f"    cache        {this_a.read_share*100:>9.0f}%   "
             f"{'healthy' if this_a.read_share >= CACHE_HEALTHY else 'below 70%, costing you'}")
    if this_a.side_cost:
        L.append(f"    subagents    {usd(this_a.side_cost):>10}   kept out of the main context")
    if top:
        L.append(f"    top project  {usd(top[1]):>10}   {short_project(top[0])}")
    redo = redo_line()
    if redo:
        L.append(f"    redos        {redo}")

    L += ["", "  CTO ITSELF",
          f"    cost         {usd(own):>10}   watched {this_a.calls:,} calls, "
          f"spoke {len(recs)} time(s)"]
    if hi <= 0 and graded:
        L.append(f"    graded       {graded:>10}   recommendation(s), none material yet")
    learned = []
    try:
        import personal
        learned = personal.digest_lines(DAYS)
    except Exception:
        pass
    if learned:
        L += ["", "  LEARNING YOU"] + [f"    {x}" for x in learned]
    if good:
        L += ["", "  WENT RIGHT", f"    {good[0].upper() + good[1:]}."]
    L += ["", "  /usage has this week's live numbers and has them better.",
          "  This has the reason they moved.",
          "  Computed on this machine; CTO never sees your sessions.", ""]
    return {"empty": False, "text": "\n".join(L), "spend": round(this_a.cost, 2),
            "calls": this_a.calls, "cache": round(this_a.read_share, 4),
            "delta": dec, "wins": wins, "graded": graded, "own_cost": round(own, 2),
            "headline": line, "action": action, "went_right": good, "learned": learned,
            "redos": redo_line()}


def compose():
    return build()["text"]


def main():
    d = build()
    if "--json" in sys.argv[1:]:
        print(json.dumps(d, indent=2))
        return
    print(style(d["text"]) if sys.stdout.isatty() else d["text"])


def style(text):
    """Direction A for the terminal (docs/brand.md): the title in copper, the
    'went right' section in sage. Email and JSON stay plain text."""
    cop, sage, bold, reset = "\033[38;5;173m", "\033[38;5;65m", "\033[1m", "\033[0m"
    out = []
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if i == 0:
            out.append(f"{cop}{bold}{ln}{reset}")
        elif ln.strip() == "WENT RIGHT" or (i and lines[i - 1].strip() == "WENT RIGHT"):
            out.append(f"{sage}{ln}{reset}")
        else:
            out.append(ln)
    return "\n".join(out)


if __name__ == "__main__":
    main()
