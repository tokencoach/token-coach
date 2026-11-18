#!/usr/bin/env python3
"""Staleness score: is CTO still telling the truth?

The value proposition dies quietly, not loudly: a pricing table drifts, a
technique card ages out, the advisor stops firing and nobody notices. This
makes decay computable instead of remembered.

Every check reports PASS / WARN / FAIL / NO DATA. It never scores a check it
cannot measure: a fabricated green is worse than an honest blank.

  selfcheck.py [--days 30] [--json]
"""
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
sys.path.insert(0, HERE)

BLENDED_PRICE = 4.0        # $/M tokens, matches roi_ledger.py
PRICE_MAX_AGE = 30         # was 45; a 50% error survived 21 days of it
LIBRARY_MAX_AGE = 60
FIRE_RATE_HI = 8.0         # firings per 100 prompts above which we are noisy

OK, WARN, FAIL, NODATA = "PASS", "WARN", "FAIL", "NO DATA"


def jsonl(name, since=None):
    out = []
    try:
        with open(os.path.join(HOME, name), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if since is not None and float(d.get("ts") or 0) < since:
                    continue
                out.append(d)
    except OSError:
        pass
    return out


def history(days):
    cut = time.time() - days * 86400
    out = []
    for d in jsonl("history.jsonl"):
        try:
            ts = datetime.fromisoformat(d.get("logged_at", "")).timestamp()
        except ValueError:
            continue
        if ts >= cut:
            out.append(d)
    # A session is logged again every time it ends, including after each resume,
    # and each line carries the session's cumulative cost. Keep the last line per
    # session: summing them all overstated spend about 6x (2026-09-25).
    last = {}
    for d in out:
        last[d.get("session_id") or d.get("logged_at")] = d
    return list(last.values())


# ---------------------------------------------------------------- checks

def check_unknown_models(hist):
    """A model absent from PRICES is silently costed at the fallback rate.
    This is the failure that overstated a month of spend by $132."""
    try:
        from usage_report import PRICES
    except Exception as e:
        return FAIL, f"cannot import PRICES ({e})"
    frags = [p[0] for p in PRICES]
    seen, unknown = set(), set()
    for s in hist:
        for m in (s.get("models") or {}):
            seen.add(m)
            if not any(fr in m for fr in frags):
                unknown.add(m)
    if not seen:
        return NODATA, "no sessions in window"
    if unknown:
        return FAIL, f"{len(unknown)} priced at fallback: {', '.join(sorted(unknown))}"
    return OK, f"all {len(seen)} models priced"


def check_price_table():
    """Catch a shadowed price entry: the bug an age check structurally cannot.

    PRICES matches on first-substring-wins, so a generic fragment placed above a
    specific one silently swallows it. "sonnet" above "sonnet-5" meant Sonnet 5
    billed at $3/$15 instead of $2/$10 for months. `pricing age` was green
    throughout, because the table had been *looked at* recently: it was just
    wrong. Freshness and correctness are different properties.
    """
    try:
        from usage_report import PRICES
    except Exception as e:
        return FAIL, f"cannot import PRICES ({e})"
    shadowed = []
    for i, (frag, inp, out) in enumerate(PRICES):
        for earlier, e_in, e_out in PRICES[:i]:
            if earlier in frag and (e_in, e_out) != (inp, out):
                shadowed.append(f"{frag} (${inp}/${out}) unreachable behind "
                                f"{earlier} (${e_in}/${e_out})")
                break
    if shadowed:
        return FAIL, "; ".join(shadowed)
    return OK, f"{len(PRICES)} entries, none shadowed"


def check_price_sources():
    """One price truth. The live table is prices.json in the corpus; usage_report
    keeps an embedded fallback, and tools/qualify.py keeps its own copy because
    it must run standalone. Both must agree with the bundled data, or the report
    and the qualifier quote different numbers for the same history. They did:
    the qualifier priced Sonnet 5 at $3 for a week after the report said $2, and
    called the same history ALREADY EFFICIENT while the product said MARGINAL."""
    try:
        import importlib.util
        import corpus
        import usage_report as U
        b = corpus._read(os.path.join(corpus.BUNDLED, "prices.json"))
        if not b:
            return FAIL, "bundled prices.json missing or unreadable"
        rows = [tuple(r) for r in b["rows"]]
        spec = importlib.util.spec_from_file_location(
            "cto_qualify", os.path.join(HERE, "..", "tools", "qualify.py"))
        q = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(q)
    except Exception as e:
        return FAIL, f"could not compare price tables ({e.__class__.__name__}: {e})"

    def want_x(model):
        for f, x in b.get("cache_read_override") or []:
            if f in model:
                return x
        return b["multipliers"]["cache_read"]

    problems = []
    if [tuple(r) for r in U.EMBEDDED_PRICES] != rows:
        problems.append("usage_report's embedded fallback differs from prices.json")
    for frag, i, o in rows:
        model = "claude-" + frag
        if tuple(q.price(model)) != (i, o):
            problems.append(f"qualify.py prices {frag} at {q.price(model)}, data says ({i}, {o})")
        if abs(q.cache_read_x(model) - want_x(model)) > 1e-9:
            problems.append(f"qualify.py cache-read multiplier for {frag} differs")
    tiers = tuple(tuple(t) for t in b.get("tiers") or ())
    if tuple(U.EMBEDDED_TIERS) != tiers:
        problems.append("usage_report's embedded price tiers differ from prices.json")
    if tuple(tuple(t) for t in getattr(q, "TIERS", ())) != tiers:
        problems.append("qualify.py price tiers differ from prices.json")
    for frag, thr, ti, to in tiers:
        if tuple(q.price("claude-" + frag, thr + 1)) != (ti, to):
            problems.append(f"qualify.py ignores the {frag} tier above {thr:,} tokens")
    m = b["multipliers"]
    if (m["cache_write_5m"], m["cache_write_1h"]) != (1.25, 2.0):
        problems.append("qualify.py hard-codes cache writes at 1.25x/2x; data changed them")
    if problems:
        return FAIL, "; ".join(problems[:3])
    return OK, f"data, fallback and qualifier agree on {len(rows)} price rows and {len(tiers)} tier(s)"


def check_corpus():
    """Is the corpus in use valid, and where did it come from?"""
    try:
        import corpus
        s = corpus.status()
        for n in corpus.FILES:
            obj, src = corpus.load_best(n)
            errs = corpus.VALIDATORS[n](obj) if obj else ["missing"]
            if errs:
                return FAIL, f"{n} ({src}) is invalid: {errs[0]}"
    except Exception as e:
        return FAIL, f"corpus unavailable ({e.__class__.__name__}: {e})"
    detail = ", ".join(f"{n.split('.')[0]} v{v} {src}" for n, v, src in s["active"])
    last = "sync off" if s["sync"] == "off" else f"last sync: {s.get('last_status') or 'never'}"
    if s.get("last_status") == "rejected":
        return WARN, f"{detail}; last sync REJECTED ({s.get('last_detail')})"
    return OK, f"{detail}; {last}"


CONTEXT_BUDGET = 1000       # always-on tokens per session before this warns


def check_context_cost():
    """CTO's own always-on cost, measured by Claude Code itself
    (`claude plugin details`), not estimated by us. Everything that sits in
    every session's context (skill and agent descriptions, the five commands)
    is counted; hooks cost nothing until they speak, and emit() logs that."""
    import re
    import shutil
    import subprocess
    exe = shutil.which("claude")
    if not exe:
        return NODATA, "the claude CLI is not on PATH, so Claude Code cannot measure it"
    try:
        out = subprocess.run([exe, "plugin", "details", "token-coach@token-coach-marketplace"],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception as e:
        return NODATA, f"claude plugin details failed ({e.__class__.__name__})"
    m = re.search(r"Always-on:\s*~?([\d.,]+)\s*(k)?\s*tok", out)
    if not m:
        return NODATA, "claude plugin details gave no always-on figure"
    tok = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
    verdict = OK if tok <= CONTEXT_BUDGET else WARN
    return verdict, (f"~{tok:,.0f} tokens in every session, measured by Claude Code "
                     f"(budget {CONTEXT_BUDGET:,})")


def check_running_version():
    """Is the CTO actually executing this session the one that is installed?
    An update writes new files and `claude plugin list` reports the new number,
    but the running app keeps the skills it registered at launch, so you can run
    a new version's number with an old version's behaviour until a full quit and
    relaunch. This compares the version of the tree these scripts run from
    against what Claude Code reports as installed, and flags a stale copy or
    leftover cached versions that could resolve to old skills."""
    import re
    import shutil
    import subprocess
    root = os.path.dirname(HERE)                      # .../<version> (scripts' parent)
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json")) as f:
            running = json.load(f).get("version")
    except Exception:
        return NODATA, "cannot read the running plugin.json"
    if "/plugins/cache/" not in HERE.replace(os.sep, "/"):
        return NODATA, f"running from a checkout ({running}), not an installed copy"
    exe = shutil.which("claude")
    if not exe:
        return NODATA, "the claude CLI is not on PATH, so the installed version cannot be read"
    try:
        out = subprocess.run([exe, "plugin", "list"], capture_output=True,
                             text=True, timeout=30).stdout
    except Exception as e:
        return NODATA, f"claude plugin list failed ({e.__class__.__name__})"
    m = re.search(r"token-coach@token-coach-marketplace.*?Version:\s*([0-9][\w.\-]*)",
                  out, re.S)
    installed = m.group(1) if m else None
    if installed and installed != running:
        return FAIL, (f"running {running} but {installed} is installed: fully quit and "
                      f"relaunch Claude Code (a new thread is not enough)")
    cache_parent = os.path.dirname(root)              # .../token-coach
    try:
        siblings = sorted(d for d in os.listdir(cache_parent)
                          if d != running and re.match(r"\d", d)
                          and os.path.isdir(os.path.join(cache_parent, d)))
    except Exception:
        siblings = []
    if siblings:
        return WARN, (f"running {running}; leftover cached version(s) {', '.join(siblings)} "
                      f"can resolve to old skills; remove them and relaunch")
    return OK, f"running the installed version ({running})"


def check_voice():
    """Every message CTO can send, rendered from the real code and checked
    against the voice (docs/problem-and-voice.md). A message that opens with
    alarm, shouts, blames, runs long, credits CTO with an ungraded saving, or
    gives no next step fails here, so the voice cannot quietly drift back."""
    try:
        import voice_check as VC
        import voice_lint as L
        msgs = VC.collect()
    except Exception as e:
        return FAIL, f"could not render messages ({e.__class__.__name__}: {e})"
    bad = [label for label, kind, text in msgs if not text or L.check(text, kind)[1]]
    if bad:
        return FAIL, (f"{len(bad)} of {len(msgs)} messages break the voice: "
                      f"{', '.join(bad[:3])}; run scripts/voice_check.py --fails")
    return OK, f"all {len(msgs)} messages pass (voice_check.py)"


def check_price_age():
    try:
        import usage_report
        stamp = getattr(usage_report, "PRICES_VERIFIED", None)
    except Exception:
        stamp = None
    if not stamp:
        return NODATA, "add PRICES_VERIFIED = 'YYYY-MM-DD' to usage_report.py"
    try:
        age = (time.time() - datetime.fromisoformat(stamp).timestamp()) / 86400
    except ValueError:
        return FAIL, f"PRICES_VERIFIED is not a date: {stamp!r}"
    verdict = OK if age <= PRICE_MAX_AGE else FAIL
    return verdict, f"verified {age:.0f}d ago (limit {PRICE_MAX_AGE}d)"


def check_library_age():
    refs = os.path.join(HERE, "..", "skills", "token-optimization", "references")
    try:
        files = [os.path.join(refs, f) for f in os.listdir(refs) if f.endswith(".md")]
    except OSError:
        return NODATA, "references directory not found"
    if not files:
        return NODATA, "no cards"
    age = (time.time() - max(os.path.getmtime(f) for f in files)) / 86400
    verdict = OK if age <= LIBRARY_MAX_AGE else WARN
    return verdict, f"newest card {age:.0f}d old ({len(files)} cards)"


def check_advisor(hist, days):
    fires = len([r for r in jsonl("ledger.jsonl", since=time.time() - days * 86400)
                 if r.get("arm") != "held"])     # held tips were never spoken
    prompts = sum(int(s.get("calls") or 0) for s in hist)
    if prompts < 100:
        return NODATA, f"only {prompts} prompts in {days}d: too few to calibrate"
    rate = 100.0 * fires / prompts
    shape = f"{fires} firings across {prompts} prompts ({rate:.2f}/100)"
    if not fires:
        return FAIL, f"silent across {prompts} prompts: advisor may be dead"
    if rate > FIRE_RATE_HI:
        return WARN, f"{shape}: noisy"
    # A low rate is the designed behaviour, not a defect: the advisor is
    # silent on the healthy path. Only true silence is a failure.
    return OK, shape


def check_self_cost(hist, days):
    rows = jsonl("usage.jsonl", since=time.time() - days * 86400)
    if not rows:
        return NODATA, "no instrumented invocations logged"
    tok = sum(int(r.get("tokens") or 0) for r in rows)
    cost = tok / 1e6 * BLENDED_PRICE
    spend = sum(float(s.get("cost") or 0) for s in hist)
    if not spend:
        return NODATA, f"own cost ${cost:.2f}; no session spend to compare"
    share = 100.0 * cost / spend
    verdict = OK if share < 1.0 else (WARN if share < 3.0 else FAIL)
    return verdict, f"${cost:.2f} of ${spend:.2f} spend ({share:.2f}%)"


def check_ledger_health(days):
    """Grades are computed on demand from history, never stored on the record,
    so this has to run the grader rather than read a field off the row.

    Only POWERED results judge the advice: a grade whose noise was wider than
    the move it looked for says nothing either way, and reading it as failure
    is how this check once failed on a ledger where no result cleared the
    noise at all (docs/learning-loop-plan.md). Repeat fires inside one window
    count once."""
    rows = [r for r in jsonl("ledger.jsonl", since=time.time() - days * 86400)
            if r.get("arm") != "held"]
    try:
        import roi_ledger as R
        hist = R.load_history()
        rows = R.independent(rows)
    except Exception as e:
        return FAIL, f"cannot load the grader ({e})"
    c = {"won": 0, "lost": 0, "flat": 0, "inconclusive": 0, "no_headroom": 0}
    for rec in rows:
        try:
            g = R.grade(rec, hist)
        except Exception:
            continue
        if g.get("status") != "graded":
            continue
        c[g.get("verdict") or "inconclusive"] = c.get(g.get("verdict") or "inconclusive", 0) + 1
    powered = c["won"] + c["lost"] + c["flat"]
    detail = (f"{c['won']} won, {c['lost']} lost, {c['flat']} no change "
              f"(powered); {c['inconclusive']} too close to call; "
              f"{c['no_headroom']} already optimal")
    if powered < 5:
        return NODATA, f"not enough signal yet: {detail}"
    if c["lost"] > c["won"]:
        return FAIL, detail
    if c["won"] == 0:
        return WARN, f"no powered gain yet: {detail}"
    return OK, detail


LINK_MAX_AGE = 30          # days before a cached link check is too old to trust


def check_links():
    """Reads the cache written by linkcheck.py. Never makes a network call.

    selfcheck runs locally and often, sometimes on a plane; a staleness audit
    that needs the internet to pass is a staleness audit nobody runs. The
    network half lives in linkcheck.py and is scheduled weekly by the ops crew.
    """
    try:
        with open(os.path.join(HOME, "link_check.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return NODATA, "never run: `python3 scripts/linkcheck.py` checks every citation"
    age = (time.time() - float(d.get("ts") or 0)) / 86400
    if d.get("offline"):
        return NODATA, f"last run {age:.0f}d ago found no network; nothing judged"
    c = d.get("counts") or {}
    dead, moved = int(c.get("dead") or 0), int(c.get("moved") or 0)
    known = int(c.get("known-dead") or 0)
    shape = (f"{int(c.get('ok') or 0)} ok, {moved} moved, {dead} dead"
             + (f", {known} known-dead" if known else "")
             + f" of {d.get('checked', 0)}: checked {age:.0f}d ago")
    if dead:
        return FAIL, shape
    if moved:
        return WARN, shape + " (canonical URLs changed)"
    if age > LINK_MAX_AGE:
        return WARN, shape + f": older than {LINK_MAX_AGE}d, re-run linkcheck.py"
    return OK, shape


EVAL_MIN_PCT = 90.0


def check_coaching():
    """Coaching quality has no compiler, so this is it.

    Runs the labelled resolver eval against the SHIPPED corpus with no per-user
    weights: a local outcome quirk must not be able to mask a regression that
    every other user would hit. A failing negative case is called out
    separately: the resolver recommending work on a task too small to justify it
    is not a scoring blemish, it is the product's core claim breaking.
    """
    try:
        import eval_resolver as E
        results, err = E.run(k=3)
    except Exception as e:
        return FAIL, f"cannot run the resolver eval ({e})"
    if err:
        return FAIL, err
    if not results:
        return NODATA, "no eval cases defined"
    sc = E.score(results)
    shape = (f"{sc['passed']}/{sc['total']} hit@3 "
             f"(positive {sc['positive_passed']}/{sc['positive']}, "
             f"negative {sc['negative_passed']}/{sc['negative']})")
    if sc["negative_passed"] < sc["negative"]:
        return FAIL, shape + ": recommending work on tasks too small to justify it"
    if sc["pct"] < EVAL_MIN_PCT:
        return FAIL, shape
    # The tuned set passing says nothing about generalisation: it scored 29/29
    # while paraphrases scored 3/10. Report the held-out number every time so the
    # flattering one can never stand alone. WARN, not FAIL: regex will not reach
    # 80% on paraphrase, and a light that can never go green gets ignored.
    try:
        held, _ = E.run(k=3, which="held_out")
        if held:
            hs = E.score(held)
            shape += f"; held-out {hs['passed']}/{hs['total']}"
            if hs["pct"] < 80:
                return WARN, shape + " (classifier does not generalise; see eval)"
    except Exception:
        pass
    return OK, shape


def check_scripts():
    """Every shipped script must at least compile.

    This check exists because a syntax error was once shipped and nobody
    noticed: the caller caught the ImportError and degraded to "unavailable",
    so the product kept running while quietly losing a feature. Defensive
    callers are correct, and they are exactly why a broken file needs something
    that is actively looking for it.
    """
    names = sorted(f for f in os.listdir(HERE) if f.endswith(".py"))
    bad = []
    for name in names:
        try:
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                compile(f.read(), name, "exec")      # parses only, writes nothing
        except SyntaxError as e:
            bad.append(f"{name}:{e.lineno}")
        except OSError as e:
            bad.append(f"{name}: unreadable ({e.strerror})")
    if bad:
        return FAIL, f"{len(bad)} will not parse: {', '.join(bad)}"
    return OK, f"all {len(names)} scripts parse"


def check_data_private():
    """CTO's folder must be no easier to read than the transcripts it is built from."""
    try:
        import private
    except Exception as e:
        return FAIL, f"cannot load private.py ({e})"
    p = private.is_private(HOME)
    if p is None:
        return NODATA, "data folder not created yet"
    if not p:
        return FAIL, "other accounts on this machine can read the data folder; run scripts/private.py"
    return OK, "data folder readable only by you (700)"


def check_knowledge(days):
    """Two ways the coaching engine rots: the corpus ages out, or the per-user
    outcome weights stop being refreshed. Both are silent, so both are checked."""
    graph = os.path.join(HERE, "..", "skills", "token-optimization",
                         "knowledge", "graph.json")
    try:
        with open(graph, encoding="utf-8") as f:
            n_nodes = len(json.load(f).get("nodes") or [])
    except (OSError, ValueError):
        return FAIL, "knowledge graph missing or unreadable"
    g_age = (time.time() - os.path.getmtime(graph)) / 86400

    stamp = os.path.join(HOME, "knowledge_refresh.json")
    try:
        with open(stamp) as f:
            w_age = (time.time() - float(json.load(f).get("ts") or 0)) / 86400
    except (OSError, ValueError):
        return WARN, (f"{n_nodes} nodes, corpus {g_age:.0f}d old; weights never "
                      f"refreshed: the SessionEnd hook may not be installed")
    if w_age > 7:
        return FAIL, f"outcome weights {w_age:.0f}d stale (refresh runs at SessionEnd)"
    verdict = OK if g_age <= LIBRARY_MAX_AGE else WARN
    return verdict, (f"{n_nodes} nodes, corpus {g_age:.0f}d old, "
                     f"weights refreshed {w_age:.1f}d ago")


def main():
    args = sys.argv[1:]
    days = 30
    if "--days" in args:
        try:
            days = int(args[args.index("--days") + 1])
        except (IndexError, ValueError):
            pass
    hist = history(days)

    checks = [
        ("unknown models", *check_unknown_models(hist)),
        ("pricing age", *check_price_age()),
        ("price table order", *check_price_table()),
        ("price sources agree", *check_price_sources()),
        ("corpus", *check_corpus()),
        ("library age", *check_library_age()),
        ("advisor calibration", *check_advisor(hist, days)),
        ("ledger health", *check_ledger_health(days)),
        ("knowledge engine", *check_knowledge(days)),
        ("coaching quality", *check_coaching()),
        ("message voice", *check_voice()),
        ("context cost", *check_context_cost()),
        ("running version", *check_running_version()),
        ("data private", *check_data_private()),
        ("scripts compile", *check_scripts()),
        ("citation links", *check_links()),
        ("self-cost", *check_self_cost(hist, days)),
    ]

    if "--json" in args:
        print(json.dumps([{"check": c, "verdict": v, "detail": d}
                          for c, v, d in checks], indent=2))
        return 1 if any(v == FAIL for _, v, _ in checks) else 0

    mark = {OK: "\033[32m●\033[0m", WARN: "\033[33m●\033[0m",
            FAIL: "\033[31m●\033[0m", NODATA: "\033[2m○\033[0m"}
    print(f"\n  CTO selfcheck · last {days} days · {len(hist)} sessions\n")
    for name, verdict, detail in checks:
        print(f"  {mark[verdict]} {name:<22} \033[2m{detail}\033[0m")
    fails = [c for c, v, _ in checks if v == FAIL]
    blanks = [c for c, v, _ in checks if v == NODATA]
    print()
    if fails:
        print(f"  \033[31mFAIL\033[0m, fix first: {', '.join(fails)}")
    elif blanks:
        print(f"  \033[2mClean, but {len(blanks)} check(s) had no data to judge.\033[0m")
    else:
        print("  \033[32mAll checks pass.\033[0m")
    print()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
