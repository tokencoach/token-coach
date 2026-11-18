#!/usr/bin/env python3
"""token-coach ROI ledger — did the advice actually work?

Records every recommendation the plugin makes, then grades it against the
session history that was already being logged. Two independent savings
derivations are computed and BOTH are reported; when they disagree materially
the disagreement is shown rather than averaged away.

Honesty contract (this is the number a user may quote, so it is fenced):
  * What is measured is CORRELATION: the metric moved after the advice.
    Causation is not established and is never claimed.
  * A recommendation with too little data on either side is reported as
    "not enough data", never as zero and never as a win.
  * Savings are API-equivalent value at list prices, not a bill.

Commands:
  record --kind K --metric M --message "..." [--session S] [--node N]
  report [days]
"""
import json
import math
import os
import sys
import time
import uuid
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from usage_report import PRICES, DEFAULT_PRICE, price_for, is_premium

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
LEDGER = os.path.join(BASE, "ledger.jsonl")
HISTORY = os.path.join(BASE, "history.jsonl")
WINDOW_DAYS = 14          # comparison window each side
MIN_SESSIONS = 3          # per side, below this we refuse to grade
DISAGREE_TOL = 0.35       # >35% apart => report both, don't reconcile

# A recommendation only counts as "worked" if the metric moved by more than
# ordinary week-to-week noise AND there was real headroom to begin with.
# Without this, a 2-point drift on an already-healthy 94% cache multiplies
# against millions of prompt tokens and manufactures a fortune out of nothing.
# A session that ends at or above this share of its window is an "overrun":
# it ran to the wall, so every turn near the end re-sent a near-full context.
# This is the thing the context advice actually asks people to stop doing.
OVERRUN_AT = 0.85

# Metrics that are bounded shares, and so get the small-sample noise floor.
SHARE_METRICS = {"read_share", "premium_share", "overrun_share",
                 "tool_result_share", "sidechain_share", "skill_share", "high_effort_share"}

# metric -> (min improvement, headroom threshold). The headroom test is
# direction-aware: a "higher is better" metric needs a baseline BELOW the
# threshold (room to rise), a "lower is better" metric needs one ABOVE it
# (room to fall). None means no headroom test applies.
#
# Without this, a 2-point drift on an already-healthy 94% cache multiplies
# against millions of prompt tokens and manufactures a fortune out of nothing.
MIN_EFFECT = {
    "read_share": (0.05, 0.75),        # +1: must start below 75% to have room
    "premium_share": (0.10, 0.15),     # -1: must be some premium spend to shift
    "overrun_share": (0.10, 0.15),     # -1: must actually be overrunning
    "cost_per_session": (0.15, None),  # -1: RELATIVE, 15% of the before mean (see below)
    # Phase 1b: each capability graded on what its own advice can move
    # (docs/learning-loop-plan.md). Sessions logged before these fields existed
    # are not zeros, they are absent, so early grades read "not enough data".
    "base_context": (0.10, None),        # -1: RELATIVE; fixed context paid every turn
    "tool_result_share": (0.05, 0.15),   # -1: tool output must be a real share to cut
    "sidechain_share": (0.05, 0.10),     # -1: there must be subagent spend to cut
    "skill_share": (0.05, 0.60),         # +1: room left to move work into skills
    "high_effort_share": (0.10, 0.20),   # -1: some high-effort spend to lower
    "cost_per_firing": (0.15, None),     # -1: RELATIVE; scheduled and loop runs only
}
# A dollar figure has no natural floor, so its target is a share of where it
# started. As an absolute $0.15 it called every shift "material" on sessions
# that average $30 to $90, and the verdict became a coin flip on the spend
# trend: one technique graded 7 wins and 8 losses (docs/learning-loop-plan.md).
RELATIVE_EFFECT = {"cost_per_session", "base_context", "cost_per_firing"}


def is_overrun(e):
    win = float(e.get("window") or 200_000)
    return 1.0 if win and float(e.get("end_context") or 0) / win >= OVERRUN_AT else 0.0


# metric -> (extractor, direction) ; direction +1 = higher is better
METRICS = {
    "read_share": (lambda e: float(e.get("read_share") or 0), +1),
    "overrun_share": (is_overrun, -1),
    "premium_share": (None, -1),   # computed from models map
    "cost_per_session": (lambda e: float(e.get("cost") or 0), -1),
    "base_context": (lambda e: _field(e, "base_context"), -1),
    "tool_result_share": (lambda e: _field(e, "tool_result_share"), -1),
    "sidechain_share": (lambda e: _field(e, "sidechain_share"), -1),
    "skill_share": (lambda e: _field(e, "skill_share"), +1),
    "high_effort_share": (lambda e: _field(e, "high_effort_share"), -1),
    # only unattended sessions (a scheduled task, or a loop that woke itself)
    "cost_per_firing": (lambda e: (float(e.get("cost") or 0) / (1 + int(e.get("wakeups") or 0))
                                   if e.get("unattended") else None), -1),
}

# `end_context` (mean end-of-session context) was the original yardstick for
# context advice and it was the wrong one. The advice says *start a fresh
# session*; the advised session's own ending therefore measures nothing, and
# the mean is dominated by whichever sessions happened to be largest. It graded
# "worse" 10 times out of 10 regardless of what the user did.
#
# Records written under the old name are graded under the new one. The
# recommendation was identical — only our instrument changed — so re-grading is
# fixing a measurement, not restating a claim.
METRIC_ALIASES = {"end_context": "overrun_share",
                  # 0.36 logged technique advice as "fit", which no extractor
                  # reads, so it could only ever grade as "no change". Any such
                  # record is graded on cost instead of silently scoring zero.
                  "fit": "cost_per_session"}


def load_history():
    by_id = {}
    try:
        with open(HISTORY, errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                k = e.get("session_id") or e.get("logged_at")
                if k:
                    by_id[k] = e
    except OSError:
        return []
    out = []
    for e in by_id.values():
        try:
            e["_ts"] = datetime.fromisoformat(e["logged_at"]).timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        out.append(e)
    return sorted(out, key=lambda e: e["_ts"])


def premium_share(e):
    models = e.get("models") or {}
    tot = sum(models.values())
    if not tot:
        return 0.0
    # usage_report.is_premium is the one rule; a fixed $5 line here kept Opus 5.5
    # ($4) out of "premium" long after the rest of CTO counted it in.
    prem = sum(v for m, v in models.items() if is_premium(m))
    return prem / tot


def _field(e, k):
    """A Phase 1b field, or None when the session predates it."""
    v = e.get(k)
    return float(v) if isinstance(v, (int, float)) else None


def metric_of(e, metric):
    if metric == "premium_share":
        return premium_share(e)
    fn = METRICS.get(metric, (None, 0))[0]
    return fn(e) if fn else 0.0


def realized_rate(entries):
    """Derivation 2 input: realized $ per 1M prompt tokens (no modelling)."""
    cost = sum(float(e.get("cost") or 0) for e in entries)
    prompt = sum(int(e.get("prompt") or 0) for e in entries)
    return (cost / prompt * 1e6) if prompt else None, prompt


def blended_input_price(entries):
    """Cost-weighted input $/MTok across the models actually used."""
    num = den = 0.0
    for e in entries:
        for m, c in (e.get("models") or {}).items():
            num += price_for(m)[0] * c
            den += c
    return (num / den) if den else DEFAULT_PRICE[0]


def grade(rec, hist):
    """→ dict with before/after metric, two savings derivations, verdict."""
    t = rec["ts"]
    # Exclude the session that was live when the advice fired. It is, by
    # construction, the session whose metric was bad enough to trigger the
    # advisory — it gets logged at SessionEnd, which lands it *after* the
    # timestamp. Leaving it in means the "after" window inherits the very
    # reading we advised against, so every recommendation grades "worse" no
    # matter how well the user acted on it. This is selection bias, not a
    # result, and it silently made the whole proof layer read as a failure.
    trigger = rec.get("session_id")
    before = [e for e in hist if t - WINDOW_DAYS * 86400 <= e["_ts"] < t]
    after = [e for e in hist if t <= e["_ts"] <= t + WINDOW_DAYS * 86400
             and not (trigger and e.get("session_id") == trigger)]
    if len(before) < MIN_SESSIONS or len(after) < MIN_SESSIONS:
        return {"status": "not enough data",
                "detail": f"{len(before)} sessions before / {len(after)} after "
                          f"(need {MIN_SESSIONS} each)"}

    metric = rec.get("metric") or "read_share"
    original_metric = metric
    metric = METRIC_ALIASES.get(metric, metric)
    if metric in METRICS:
        # A metric that does not apply to a session (no Phase 1b fields yet, or
        # not a scheduled run) leaves that session out; it is not a zero.
        before = [e for e in before if metric_of(e, metric) is not None]
        after = [e for e in after if metric_of(e, metric) is not None]
        if len(before) < MIN_SESSIONS or len(after) < MIN_SESSIONS:
            return {"status": "not enough data",
                    "detail": f"{len(before)} sessions before / {len(after)} after carry "
                              f"{metric} (need {MIN_SESSIONS} each)"}
    if metric not in METRICS:
        # "none" is advice no cost number can judge (a verification habit may
        # cost more and still be right). Never a saving, never a loss.
        return {"status": "not cost-graded",
                "detail": f"'{original_metric}' is not a cost metric"}
    direction = METRICS.get(metric, (None, +1))[1]
    m_before = sum(metric_of(e, metric) for e in before) / len(before)
    m_after = sum(metric_of(e, metric) for e in after) / len(after)
    moved = (m_after - m_before) * direction        # positive = improvement

    # ---- Derivation 1: model the mechanism (metric shift × price delta) ----
    d1 = None
    _, prompt_after = realized_rate(after)
    p_in = blended_input_price(after)
    if metric == "read_share" and prompt_after:
        # tokens moved from cache-write to cache-read; write multiplier taken
        # from what was actually observed (1h writes dominate in practice)
        shifted = prompt_after * (m_after - m_before)
        d1 = shifted * (2.0 - 0.1) * p_in / 1e6
    elif metric == "premium_share" and prompt_after:
        # work moved off premium tier: price delta between tiers, per token
        d1 = prompt_after * (m_before - m_after) * (5.0 - 3.0) / 1e6
    # overrun_share deliberately has NO mechanism derivation. Modelling it would
    # mean guessing how much longer an avoided session *would* have run — a
    # number nobody can observe, multiplied by a large token volume. That is
    # exactly the shape of the $582 phantom this ledger was built to reject.
    # Derivation 2 (realized unit cost, no modelling) carries it alone, the
    # report says so, and the ceiling still clamps the result.

    # ---- Derivation 2: realized unit cost, no mechanism assumed ----
    r_before, _ = realized_rate(before)
    r_after, prompt_a = realized_rate(after)
    d2 = ((r_before - r_after) * prompt_a / 1e6) if (r_before and r_after and prompt_a) else None

    # ---- effect-size gate: is this a result, or is it drift? ----
    min_move, headroom_at = MIN_EFFECT.get(metric, (0.05, None))
    target = min_move * abs(m_before) if metric in RELATIVE_EFFECT else min_move

    # Noise floor. A share computed over a handful of sessions is jumpy: with
    # 11 sessions before and 14 after, ONE session flipping moves the share by
    # nine points, which would sail past a flat ten-point threshold and get
    # reported as a result. So the movement must also clear the sampling error
    # of the two windows (doubled ~ 95%).
    #
    # For the continuous shares (read_share, premium_share) the binomial SE
    # overstates the true noise, deliberately. Erring toward "not proven" is
    # the only safe direction for a number shown to a paying customer. Cost per
    # session is a plain mean, so it gets the Welch SE of the difference.
    se = 0.0
    if metric in SHARE_METRICS:
        pooled = (m_before + m_after) / 2.0
        se = math.sqrt(max(pooled * (1.0 - pooled), 1e-9)
                       * (1.0 / len(before) + 1.0 / len(after)))
    else:
        vb = [metric_of(e, metric) for e in before]
        va = [metric_of(e, metric) for e in after]
        se = math.sqrt(_var(vb) / len(vb) + _var(va) / len(va))
    noise = 2.0 * se
    if headroom_at is None:
        has_headroom = True
    elif direction > 0:
        has_headroom = m_before < headroom_at      # room left to rise
    else:
        has_headroom = m_before > headroom_at      # room left to fall
    material = abs(moved) >= max(target, noise) and has_headroom
    # Could this test have seen the move we were looking for? When the noise
    # is wider than the target, "no change" is not evidence of anything, and
    # must never set a technique aside.
    powered = noise <= target
    if not has_headroom:
        verdict = "no_headroom"
    elif material:
        verdict = "won" if moved > 0 else "lost"
    else:
        verdict = "flat" if powered else "inconclusive"

    # ---- reconcile (never average, show disagreement) ----
    agree = None
    if d1 is not None and d2 is not None:
        hi, lo = max(abs(d1), abs(d2)), min(abs(d1), abs(d2))
        agree = (hi - lo) / hi < DISAGREE_TOL if hi > 0.01 else True

    # ---- ceiling: never claim more than total spend actually fell ----
    spend_before = sum(float(e.get("cost") or 0) for e in before) / len(before) * len(after)
    spend_after = sum(float(e.get("cost") or 0) for e in after)
    realized_drop = max(0.0, spend_before - spend_after)
    d1 = None if d1 is None else max(min(d1, realized_drop), -realized_drop)
    d2 = None if d2 is None else max(min(d2, realized_drop), -realized_drop)

    return {"status": "graded", "metric": metric, "original_metric": original_metric,
            "single_derivation": d1 is None or d2 is None,
            "before": m_before, "after": m_after, "moved": moved,
            "n_before": len(before), "n_after": len(after),
            "d1": d1, "d2": d2, "agree": agree,
            "material": material, "ceiling": realized_drop,
            "target": target, "noise": noise, "powered": powered, "verdict": verdict}


def _var(xs):
    """Sample variance; 0 for fewer than two values."""
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def independent(records):
    """One observation per experiment. The same advice fired again inside the
    comparison window of an earlier fire shares that fire's after-window, so it
    is the same experiment counted twice, not new evidence. Keeps the first
    fire of each run; the key is the technique, or kind+metric when untagged."""
    kept, last = [], {}
    for rec in sorted(records, key=lambda r: float(r.get("ts") or 0)):
        key = rec.get("node") or f"{rec.get('kind')}:{rec.get('metric')}"
        t = float(rec.get("ts") or 0)
        if key in last and t - last[key] < WINDOW_DAYS * 86400:
            continue
        last[key] = t
        kept.append(rec)
    return kept


def record(kind, metric, message, session=None, node=None, project=None, ts=None, arm=None,
           key=None):
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    rec = {"id": uuid.uuid4().hex[:8], "ts": ts or time.time(), "kind": kind,
           "metric": metric, "message": message[:400], "session_id": session}
    if node:
        rec["node"] = node      # lets the knowledge weights credit the right technique
    if project:
        rec["project"] = project  # lets the personal model grade it in that repo
    if arm in ("fired", "held"):
        rec["arm"] = arm        # the holdout (docs/proof-protocol.md); none = before it
    if key:
        rec["key"] = key        # which tip (ctx85, rightsize, tech:...), for adoption
    with open(LEDGER, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec["id"]


def load_ledger(include_held=False):
    """Every recommendation CTO made. A HELD one was drawn into the holdout and
    never shown, so it is not advice the user received: it is left out unless
    the caller is the proof analysis comparing the two arms. Defaulting to out
    is what keeps it from counting as evidence, a saving, or a loop to close."""
    out = []
    try:
        with open(LEDGER, errors="replace") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    if not include_held:
        out = [r for r in out if r.get("arm") != "held"]
    return sorted(out, key=lambda r: r.get("ts") or 0)


# A command turn costs: the command body sent as the prompt, the script output
# it embeds, and Claude's reply. Measured across the shipped commands, ~1,200
# tokens is a fair middle. Deliberately not tuned downward — understating our
# own cost is exactly the dishonesty this feature exists to avoid.
CMD_TOKENS = 1200
BLENDED_PRICE = 4.0        # $/MTok, input+output blended across typical use


def cto_cost(days):
    """→ (dollars, {breakdown}) for what CTO itself consumed. Never guesses high
    on savings or low on cost."""
    since = (datetime.now() - timedelta(days=days)).timestamp()
    cmds = hooks = hook_tokens = 0
    try:
        with open(os.path.join(BASE, "usage.jsonl"), errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if float(e.get("ts") or 0) < since:
                    continue
                if e.get("feature") == "hook":
                    hooks += 1
                    hook_tokens += int(e.get("tokens") or 0)
                else:
                    cmds += 1
    except OSError:
        pass
    tokens = cmds * CMD_TOKENS + hook_tokens
    return tokens * BLENDED_PRICE / 1e6, {
        "commands": cmds, "cmd_tokens": cmds * CMD_TOKENS,
        "hooks": hooks, "hook_tokens": hook_tokens, "tokens": tokens}


def summarize(recs, hist):
    """→ (graded, wins, total_lo, total_hi) for a set of ledger records — the
    pure-aggregation half of the report below, reused by the weekly digest so
    the win/savings math has one source of truth."""
    graded = wins = 0
    total_lo = total_hi = 0.0
    for r in recs:
        g = grade(r, hist)
        if g["status"] != "graded":
            continue
        graded += 1
        if not g["material"]:
            continue
        vals = [v for v in (g["d1"], g["d2"]) if v is not None]
        if vals:
            lo, hi = min(vals), max(vals)
            if g["moved"] > 0 and hi > 0:
                wins += 1
                total_lo += max(0.0, lo)
                total_hi += hi
    return graded, wins, total_lo, total_hi


def fmt_metric(metric, v):
    if metric in SHARE_METRICS and metric != "overrun_share":
        return f"{v * 100:.0f}%"
    if metric == "base_context":
        return f"{v / 1000:.0f}k tokens"
    if metric == "overrun_share":
        return f"{v * 100:.0f}% of sessions"
    return f"${v:.2f}"


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "record":
        args = sys.argv[2:]
        g = lambda flag, d=None: (args[args.index(flag) + 1]
                                  if flag in args and args.index(flag) + 1 < len(args) else d)
        rid = record(g("--kind", "general"), g("--metric", "read_share"),
                     g("--message", ""), g("--session"), g("--node"), arm=g("--arm"),
                     key=g("--key"))
        print(rid)
        return

    days = 90
    for a in sys.argv[1:]:
        if a.isdigit():
            days = int(a)
    recs = [r for r in load_ledger()
            if r.get("ts", 0) >= (datetime.now() - timedelta(days=days)).timestamp()]
    hist = load_history()

    print(f"TOKEN-COACH ROI LEDGER · last {days} days · API-equivalent value")
    try:
        import units
        if units.report_note():
            print(f"  {units.report_note()}")
    except Exception:
        pass
    if not recs:
        print("\n  No recommendations recorded yet.")
        print("  The ledger fills as the live advisor fires and as you run")
        print("  /token-coach:cto my habits, then it grades whether each one moved the number.")
        return

    print()
    for r in recs:
        when = datetime.fromtimestamp(r["ts"]).strftime("%d %b")
        g = grade(r, hist)
        head = f"  [{when}] {r.get('kind', '?'):<8}"
        if g["status"] != "graded":
            print(f"{head} pending — {g['detail']}")
            continue
        m = g["metric"]
        arrow = "improved" if g["moved"] > 0 else ("worse" if g["moved"] < 0 else "flat")
        print(f"{head} {m}: {fmt_metric(m, g['before'])} → {fmt_metric(m, g['after'])} "
              f"({arrow}, n={g['n_before']}/{g['n_after']})")
        if not g["material"]:
            print("           movement is within normal drift — not counted as a result")
        elif g["agree"] is False:
            print(f"           two derivations disagree: mechanism ${g['d1']:.2f} vs "
                  f"realized ${g['d2']:.2f} — treat as a range, not a figure")
        elif g.get("single_derivation"):
            print("           single derivation (realized cost only) — no mechanism "
                  "model exists for this metric, so it is not cross-checked")
        if r.get("message"):
            print(f"           “{r['message'][:88]}”")

    graded, wins, total_lo, total_hi = summarize(recs, hist)
    print(f"\n  {len(recs)} recommendations · {graded} gradeable · {wins} followed by improvement")

    # ---- the net line: our own cost subtracted from what we can claim ----
    cost, br = cto_cost(days)
    print("\nNET")
    if total_hi > 0:
        span = (f"${total_lo:>8.2f}" if abs(total_hi - total_lo) < 0.005
                else f"${total_lo:>8.2f} – ${total_hi:.2f}")
        print(f"  associated saving   {span}")
    else:
        print(f"  associated saving   {'—':>9}   (no recommendation has produced a "
              f"measurable result yet)")
    if br["tokens"] == 0:
        print(f"  CTO's own cost      {'—':>9}   (usage tracking starts from this version; "
              f"no data yet)")
        print("  net                 unavailable until both sides have data")
        print("\n  Refusing to show a net figure with only one side measured — that would")
        print("  flatter us by construction.")
    else:
        print(f"  CTO's own cost      ${cost:>8.2f}   "
              f"({br['commands']} command runs ~{br['cmd_tokens']:,} tok, "
              f"{br['hooks']} hook lines {br['hook_tokens']:,} tok)")
        lo_net, hi_net = total_lo - cost, total_hi - cost
        verdict = ("worth it" if lo_net > 0 else
                   ("probably worth it" if hi_net > 0 else "not paying for itself yet"))
        print(f"  net                 ${lo_net:>8.2f} – ${hi_net:.2f}   ({verdict})")

    print("\n  Honest accounting:")
    print("  - Savings counted are ONLY graded recommendations. Prompt caching saves")
    print("    far more, but Claude Code does that automatically — it is not ours to claim.")
    print("  - Correlation, not proof: the metric moved after the advice; other causes")
    print("    are not excluded. Where a range is shown it is two independent")
    print("    derivations, never averaged; a single figure means only realized cost")
    print("    could be measured.")
    print("  - Small samples are held to a sampling-error floor, so a share that moved")
    print("    because one session flipped is reported as drift, not as a result.")
    print("  - Our cost uses a deliberately generous per-command estimate; if anything")
    print("    the net is understated.")


if __name__ == "__main__":
    main()
