#!/usr/bin/env python3
"""token-coach: usage & cost report from local Claude Code transcripts.

Claude Code writes every session to ~/.claude/projects/<project>/<session>.jsonl,
including exact per-call token usage (input, output, cache read, cache creation
split by TTL) and the model that served it. This script parses those files,
dedupes API calls, prices them, and prints a compact report.

Entirely local — no network calls, nothing leaves the machine.
Costs are API-equivalent value; on Pro/Max subscriptions this measures quota
consumption, not billing.

Usage: usage_report.py [summary|today|week|month|all|session]   (default: summary)
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta
from glob import glob

# ---------------------------------------------------------------- pricing
# $/MTok (input, output). Cache pricing derives from the input rate:
#   cache read = 0.10x · 5m cache write = 1.25x · 1h cache write = 2.0x
# First substring match wins, so specific fragments come before generic ones.
#
# Bump PRICES_VERIFIED only when the whole table has been checked against
# first-party pricing docs — selfcheck.py fails the run once it is 45 days old,
# and a stale table silently corrupts every figure downstream.
PRICES_VERIFIED = "2026-12-26"
PRICES = [
    # Order matters: first substring match wins, so every specific fragment must
    # sit above the generic family name. "sonnet-5" below "sonnet" would never
    # be reached — which is exactly the bug this table shipped with.
    ("fable-5-2", 8.0, 40.0),
    ("mythos-5-2", 8.0, 40.0),
    ("fable-5-1", 10.0, 50.0),
    ("mythos-5-1", 10.0, 50.0),
    ("fable-5", 10.0, 50.0),
    ("mythos", 10.0, 50.0),
    ("opus-5-6", 4.0, 20.0),
    ("opus-5-5", 4.0, 20.0),
    ("opus-5", 5.0, 25.0),
    ("opus-4-8", 5.0, 25.0),
    ("opus-4-7", 5.0, 25.0),
    ("opus-4-6", 5.0, 25.0),
    ("opus-4-5", 5.0, 25.0),
    ("opus", 15.0, 75.0),        # opus 4.1 / 4.0 / 3
    # Sonnet 5 is $2/$10, NOT $3/$15. The $2/$10 launch price became standard;
    # the scheduled 2026-09-01 rise to $3/$15 was cancelled. Priced against the
    # generic "sonnet" row, this overstated Sonnet 5 by 50% — and Sonnet 5 was
    # 42% of one real user's spend, so the monthly total was out by ~$5,800.
    ("sonnet-5", 2.0, 10.0),
    ("sonnet", 3.0, 15.0),       # sonnet 4.6 / 4.5 / 4
    ("haiku-5-5", 0.1, 0.5),     # $0.50/$2.50 above a 100K-token prompt: see TIERS
    ("haiku-4-5", 1.0, 5.0),
    ("3-5-haiku", 0.8, 4.0),
    ("haiku", 0.25, 1.25),
]
DEFAULT_PRICE = (3.0, 15.0)      # unknown model -> priced as Sonnet, flagged "~"
CACHE_READ_X, CACHE_5M_X, CACHE_1H_X = 0.10, 1.25, 2.0

# Cache reads are 0.1x base input on every model EXCEPT Fable 5.1 and Mythos
# 5.1, which are 0.025x ($0.25/MTok). A flat 0.1x overstates those by 4x on the
# cache-read line, which for a warm session is most of the bill.
CACHE_READ_OVERRIDE = (("fable-5-2", 0.025), ("mythos-5-2", 0.025),
                       ("fable-5-1", 0.025), ("mythos-5-1", 0.025),
                       ("opus-5-6", 0.05), ("opus-5-5", 0.05),
                       ("sonnet-5-5", 0.05), ("sonnet-5-6", 0.05))


def cache_read_x(model):
    m = (model or "").lower().replace(".", "-")
    r = _openrouter(model)
    if r and r[2] is not None:
        return r[2]
    for frag, mult in CACHE_READ_OVERRIDE:
        if frag in m:
            return mult
    return CACHE_READ_X

# A request whose prompt (fresh input plus cache reads and writes) exceeds the
# threshold bills the WHOLE request at the higher rate. Haiku 5.5 is $0.10/$0.50
# only under 100K; Claude Code contexts often run past that, so pricing it flat
# would understate real Haiku 5.5 sessions by up to 5x.
TIERS = (("haiku-5-5", 100_000, 0.5, 2.5),)

# models with a 1M-token context window (everything else assumed 200K)
BIG_CONTEXT = ("fable", "mythos", "opus-5", "opus-4-6", "opus-4-7", "opus-4-8",
               "sonnet-4-6", "sonnet-5", "haiku-5-5", "[1m]")

# Everything above is the last-resort fallback. The live table is prices.json in
# the corpus (the bundled copy, or the synced one when it is newer), so a price
# change or a model released tomorrow is a data update that reaches every
# install without a plugin release. selfcheck compares the two, so the fallback
# cannot quietly drift from the data.
BATCH_X = 0.5            # Message Batches API: all usage at half price
EMBEDDED_PRICES = list(PRICES)
EMBEDDED_TIERS = tuple(TIERS)
PRICES_SOURCE = "embedded"


def _apply_price_data():
    global PRICES, PRICES_VERIFIED, DEFAULT_PRICE, CACHE_READ_OVERRIDE, BIG_CONTEXT, TIERS
    global CACHE_READ_X, CACHE_5M_X, CACHE_1H_X, PRICES_SOURCE, BATCH_X
    try:
        import corpus
        data, src = corpus.load_best("prices.json")
        if not data or corpus.validate_prices(data):
            return
    except Exception:
        return
    PRICES = [tuple(r) for r in data["rows"]]
    PRICES_VERIFIED = str(data["verified"])
    DEFAULT_PRICE = tuple(data["default"])
    CACHE_READ_OVERRIDE = tuple(tuple(r) for r in data.get("cache_read_override") or ())
    if data.get("big_context"):
        BIG_CONTEXT = tuple(data["big_context"])
    TIERS = tuple(tuple(t) for t in data.get("tiers") or ())
    m = data["multipliers"]
    CACHE_READ_X, CACHE_5M_X, CACHE_1H_X = m["cache_read"], m["cache_write_5m"], m["cache_write_1h"]
    if isinstance(m.get("batch"), (int, float)) and 0 < m["batch"] <= 1:
        BATCH_X = m["batch"]
    PRICES_SOURCE = src


_apply_price_data()


def _norm(model):
    # OpenRouter writes Anthropic ids with dots ("anthropic/claude-opus-5.5");
    # CTO's table uses hyphens. Without this, Opus 5.5 matches the Opus 5 row.
    return (model or "").lower().replace(".", "-")


def _openrouter(model):
    if "/" not in (model or "") or (model or "").lower().startswith("anthropic/"):
        return None
    try:
        import openrouter
        return openrouter.lookup(model)
    except Exception:
        return None


def price_for(model):
    m = _norm(model)
    for frag, i, o in PRICES:
        if frag in m:
            return i, o, True
    r = _openrouter(model)      # GPT, DeepSeek, GLM, Qwen... through OpenRouter
    if r:
        return r[0], r[1], True
    return DEFAULT_PRICE[0], DEFAULT_PRICE[1], False


# The rung CTO points repeatable work at. "Premium" means meaningfully pricier
# than it, read from the synced price table, so the line moves with prices. A
# fixed dollar line went stale once already: Opus 5.5 ($4/M input) slipped under
# a $5 cut-off and its spend stopped counting as premium.
WORKHORSE = "claude-sonnet-5"
PREMIUM_RATIO = 1.5


def is_premium(model):
    return price_for(model)[0] > PREMIUM_RATIO * price_for(WORKHORSE)[0]


def price_at(model, prompt_tokens=0):
    """(input, output, known) for one request, applying a tier when the prompt
    is over its threshold."""
    i, o, known = price_for(model)
    m = _norm(model)
    for frag, thr, ti, to in TIERS:
        if frag in m and prompt_tokens > thr:
            return ti, to, known
    return i, o, known


def cost_of(r):
    prompt = r["inp"] + r["cr"] + r["c5"] + r["c1"]
    i, o, _ = price_at(r["model"], prompt)
    return (r["inp"] * i + r["out"] * o + r["cr"] * i * cache_read_x(r["model"])
            + r["c5"] * i * CACHE_5M_X + r["c1"] * i * CACHE_1H_X) / 1e6


def window_for(model, ctx=0):
    m = _norm(model)
    w = 1_000_000 if any(b in m for b in BIG_CONTEXT) else 200_000
    return 1_000_000 if ctx > w else w  # a context past 200k proves a 1M window, whatever the model list says


# ---------------------------------------------------------------- parsing
def parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        return None


def load_records(since=None):
    """Yield one dict per deduped API call across all projects."""
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    seen = set()
    for path in sorted(glob(os.path.join(root, "*", "*.jsonl"))):
        try:
            if since and os.path.getmtime(path) < since:
                continue  # untouched since window start -> holds nothing newer
        except OSError:
            continue
        project = os.path.basename(os.path.dirname(path))
        session = os.path.basename(path)[:-len(".jsonl")]
        try:
            fh = open(path, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"assistant"' not in line or '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message") or {}
                u = msg.get("usage") or {}
                model = msg.get("model") or ""
                if not u or model in ("", "<synthetic>"):
                    continue
                key = msg.get("id") or d.get("requestId") or d.get("uuid")
                if key is not None:
                    if key in seen:
                        continue  # same message split across content-block lines
                    seen.add(key)
                ts = parse_ts(d.get("timestamp"))
                if ts is None or (since and ts < since):
                    continue
                cc = u.get("cache_creation") or {}
                c5 = cc.get("ephemeral_5m_input_tokens")
                c1 = cc.get("ephemeral_1h_input_tokens")
                if c5 is None and c1 is None:  # older schema: only the total
                    c5, c1 = int(u.get("cache_creation_input_tokens") or 0), 0
                yield {
                    "ts": ts, "model": model,
                    "inp": int(u.get("input_tokens") or 0),
                    "out": int(u.get("output_tokens") or 0),
                    "cr": int(u.get("cache_read_input_tokens") or 0),
                    "c5": int(c5 or 0), "c1": int(c1 or 0),
                    "project": project, "session": session,
                    "side": bool(d.get("isSidechain")),
                }


# ---------------------------------------------------------------- helpers
def tok(n):
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.1f}k"
    return f"{n / 1e6:.2f}M"


def usd(c):
    # sign outside the symbol: "-$45.87", never "$-45.865"
    sign, a = ("-" if c < 0 else ""), abs(c)
    return f"{sign}${a:,.2f}" if a >= 10 else f"{sign}${a:.3f}"


def short_model(model):
    m = model.replace("claude-", "")
    return re.sub(r"-2\d{7}$", "", m)


def short_project(p):
    return p.lstrip("-").replace("-Users-", "").split("-Desktop-")[-1][-34:]


class Agg:
    __slots__ = ("inp", "out", "cr", "c5", "c1", "cost", "calls", "side_cost")

    def __init__(self):
        self.inp = self.out = self.cr = self.c5 = self.c1 = self.calls = 0
        self.cost = self.side_cost = 0.0

    def add(self, r, c):
        self.inp += r["inp"]; self.out += r["out"]; self.cr += r["cr"]
        self.c5 += r["c5"]; self.c1 += r["c1"]; self.calls += 1
        self.cost += c
        if r["side"]:
            self.side_cost += c

    @property
    def prompt(self):
        return self.inp + self.cr + self.c5 + self.c1

    @property
    def read_share(self):
        return self.cr / self.prompt if self.prompt else 0.0


def current_session_file():
    """Newest transcript in this cwd's project dir, else newest anywhere."""
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    munged = re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
    candidates = glob(os.path.join(root, munged, "*.jsonl")) or \
        glob(os.path.join(root, "*", "*.jsonl"))
    return max(candidates, key=os.path.getmtime) if candidates else None


# ---------------------------------------------------------------- rendering
def render_models(records_costs, title):
    per = {}
    total = 0.0
    for r, c in records_costs:
        per.setdefault(r["model"], Agg()).add(r, c)
        total += c
    print(f"\nBY MODEL ({title})")
    print(f"  {'model':<22}{'calls':>6}{'output':>9}{'prompt':>9}{'cost':>10}{'%':>5}")
    for model, a in sorted(per.items(), key=lambda kv: -kv[1].cost):
        _, _, known = price_for(model)
        mark = "" if known else "~"
        pct = 100 * a.cost / total if total else 0
        print(f"  {short_model(model)[:21]:<22}{a.calls:>6}{tok(a.out):>9}"
              f"{tok(a.prompt):>9}{usd(a.cost) + mark:>10}{pct:>4.0f}%")
    return total, per


def render_cache(a, title):
    i_price = 5.0  # blended display only; per-model rates already in costs
    print(f"\nCACHE ECONOMICS ({title})")
    if not a.prompt:
        print("  no prompt tokens in window")
        return
    saved = 0.0  # what the cached reads would have cost at full input price
    # approximate with weighted per-model handled in cost; use ratio message:
    print(f"  prompt tokens served from cache: {a.read_share * 100:.0f}%"
          f"   (healthy is 70%+)")
    print(f"  reads {tok(a.cr)} @0.1x · writes 5m {tok(a.c5)} @1.25x · "
          f"1h {tok(a.c1)} @2.0x · uncached {tok(a.inp)} @1x")


def render_flags(a, per_model, sess_ctx):
    flags = []
    if a.prompt > 200_000 and a.read_share < 0.60:
        flags.append(f"Cache warmth is low ({a.read_share*100:.0f}% reads). Cold "
                     "restarts / long gaps between messages re-write the whole "
                     "context at 1.25-2x price. Keep iterating inside a session; "
                     "don't restart without reason.")
    if a.cost > 0.5:
        prem = sum(x.cost for m, x in per_model.items() if is_premium(m))
        if prem / a.cost > 0.85:
            flags.append(f"{prem / a.cost * 100:.0f}% of spend is on premium models. "
                         "Mechanical tasks (renames, formatting, boilerplate, "
                         "commit messages) run fine on Haiku/Sonnet at 1/10-1/3 "
                         "the price - see /token-coach:task.")
        out_cost = sum(price_for(m)[1] * x.out / 1e6 for m, x in per_model.items())
        if out_cost / a.cost > 0.55:
            flags.append(f"{out_cost / a.cost * 100:.0f}% of spend is output tokens "
                         "(5x input price). Ask for terse output when you only "
                         "need answers, not essays.")
    if sess_ctx and sess_ctx[0] > 150_000:
        flags.append(f"Current session context is ~{tok(sess_ctx[0])} of "
                     f"{tok(sess_ctx[1])}. Every future turn re-sends it. "
                     "/clear between unrelated tasks; /compact at checkpoints; "
                     "push exploration into subagents.")
    print("\nFLAGS")
    if flags:
        for f in flags:
            print(f"  * {f}")
    else:
        print("  * No red flags: cache warm, model mix and context size look sane.")


def session_detail(verbose=False):
    path = current_session_file()
    if not path:
        return None
    recs = []
    seen = set()
    session = os.path.basename(path)[:-len(".jsonl")]
    with open(path, errors="replace") as fh:
        for line in fh:
            if '"assistant"' not in line or '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") != "assistant":
                continue
            msg = d.get("message") or {}
            u = msg.get("usage") or {}
            model = msg.get("model") or ""
            if not u or model in ("", "<synthetic>"):
                continue
            key = msg.get("id") or d.get("uuid")
            if key is not None:
                if key in seen:
                    continue
                seen.add(key)
            cc = u.get("cache_creation") or {}
            c5, c1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
            if c5 is None and c1 is None:
                c5, c1 = int(u.get("cache_creation_input_tokens") or 0), 0
            recs.append({"ts": 0, "model": model,
                         "inp": int(u.get("input_tokens") or 0),
                         "out": int(u.get("output_tokens") or 0),
                         "cr": int(u.get("cache_read_input_tokens") or 0),
                         "c5": int(c5 or 0), "c1": int(c1 or 0),
                         "project": "", "session": session,
                         "side": bool(d.get("isSidechain"))})
    if not recs:
        return None
    a = Agg()
    for r in recs:
        a.add(r, cost_of(r))
    main = [r for r in recs if not r["side"]] or recs
    last = main[-1]
    ctx = last["inp"] + last["cr"] + last["c5"] + last["c1"] + last["out"]
    win = window_for(last["model"])
    print(f"\nCURRENT SESSION  {session[:8]} · {short_project(os.path.basename(os.path.dirname(path)))}")
    print(f"  {a.calls} API calls · output {tok(a.out)} · cost {usd(a.cost)}"
          + (f" (subagents {usd(a.side_cost)})" if a.side_cost else ""))
    print(f"  context now ~ {tok(ctx)} / {tok(win)} ({100 * ctx / win:.0f}%) · "
          f"cache reads {a.read_share * 100:.0f}% of prompt")
    if verbose:
        render_models([(r, cost_of(r)) for r in recs], "this session")
        render_cache(a, "this session")
    return ctx, win


# ---------------------------------------------------------------- main
def main():
    scope = (sys.argv[1].lower() if len(sys.argv) > 1 else "summary").strip() or "summary"
    now = datetime.now()
    starts = {
        "today": now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(),
        "week": (now - timedelta(days=7)).timestamp(),
        "month": (now - timedelta(days=30)).timestamp(),
        "all": None,
    }

    if scope == "session":
        print("TOKEN-COACH · CURRENT SESSION DETAIL")
        if session_detail(verbose=True) is None:
            print("  no transcript found for this directory")
        return

    if scope in ("today", "week", "month", "all"):
        since = starts[scope]
        rc = [(r, cost_of(r)) for r in load_records(since)]
        print(f"TOKEN-COACH · {scope.upper()} · {len(rc)} API calls · local data only")
        if not rc:
            print("  no usage found in this window")
            return
        total, per = render_models(rc, scope)
        a = Agg()
        for r, c in rc:
            a.add(r, c)
        render_cache(a, scope)
        projects = {}
        for r, c in rc:
            projects[r["project"]] = projects.get(r["project"], 0.0) + c
        print(f"\nTOP PROJECTS ({scope})")
        for p, c in sorted(projects.items(), key=lambda kv: -kv[1])[:5]:
            print(f"  {usd(c):>9}  {short_project(p)}")
        print(f"\nTOTAL {usd(total)}  (API-equivalent; on Pro/Max this is quota, not a bill)")
        return

    # ---- default: summary ----
    month_rc = [(r, cost_of(r)) for r in load_records(starts["month"])]
    print(f"TOKEN-COACH USAGE REPORT · {now:%Y-%m-%d %H:%M} · local transcripts only")
    if not month_rc:
        print("  no usage found in the last 30 days")
        return
    rows = []
    for name, key in (("Today", "today"), ("Last 7 days", "week"), ("Last 30 days", "month")):
        s = starts[key]
        sub = [(r, c) for r, c in month_rc if r["ts"] >= s]
        a = Agg()
        for r, c in sub:
            a.add(r, c)
        rows.append((name, a))
    print(f"\n  {'window':<14}{'calls':>6}{'output':>9}{'cache-rd':>10}{'cache-wr':>10}{'cost':>10}")
    for name, a in rows:
        print(f"  {name:<14}{a.calls:>6}{tok(a.out):>9}{tok(a.cr):>10}"
              f"{tok(a.c5 + a.c1):>10}{usd(a.cost):>10}")

    total, per = render_models(month_rc, "30d")
    a30 = rows[2][1]
    render_cache(a30, "30d")

    projects = {}
    for r, c in month_rc:
        projects[r["project"]] = projects.get(r["project"], 0.0) + c
    print("\nTOP PROJECTS (30d)")
    for p, c in sorted(projects.items(), key=lambda kv: -kv[1])[:3]:
        print(f"  {usd(c):>9}  {short_project(p)}")

    sess_ctx = session_detail()
    render_flags(a30, per, sess_ctx)
    print(f"\nTOTAL 30d {usd(total)}  (API-equivalent; on Pro/Max this is quota, not a bill)")
    print("Scopes: /token-coach:cto spend today|week|month|all|session")


if __name__ == "__main__":
    main()
