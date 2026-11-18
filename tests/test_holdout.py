#!/usr/bin/env python3
"""Holdout tests (docs/proof-protocol.md): 1 graded tip in 5 is held back,
unseen and logged, so CTO can compare what happened with and without it.
Safety is never held, a held tip is never redrawn, and a held tip can never
count as advice the user received.

  python3 tests/test_holdout.py      exit 1 on any failure
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
HOOK = os.path.join(SCRIPTS, "live_advisor.py")
sys.path.insert(0, SCRIPTS)
import live_advisor as L     # noqa: E402


def home(holdout=None):
    d = tempfile.mkdtemp(prefix="cto-holdout-")
    base = os.path.join(d, ".claude", "token-coach")
    os.makedirs(base)
    if holdout is not None:
        with open(os.path.join(base, "config.json"), "w") as f:
            json.dump({"holdout": holdout}, f)
    return d


def env_for(h):
    e = {k: v for k, v in os.environ.items() if k not in ("TOKEN_COACH_QUIET", "TOKEN_COACH_NO_HOLDOUT")}
    e["HOME"] = h
    return e


def say(h, sid, prompt, tp):
    o = subprocess.run([sys.executable, HOOK], env=env_for(h), capture_output=True, text=True,
                       input=json.dumps({"session_id": sid, "prompt": prompt, "cwd": h,
                                         "transcript_path": tp})).stdout.strip()
    return json.loads(o)["hookSpecificOutput"]["additionalContext"] if o else ""


def transcript(h, sid, cache_read):
    p = os.path.join(h, f"{sid}.jsonl")
    with open(p, "w") as f:
        f.write(json.dumps({"type": "assistant", "message": {"model": "claude-haiku-4-5", "usage": {
            "input_tokens": 1000, "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": 1000, "output_tokens": 500}}}) + "\n")
    return p


def ledger(h, held=False):
    p = os.path.join(h, ".claude", "token-coach", "ledger.jsonl")
    rows = [json.loads(x) for x in open(p)] if os.path.exists(p) else []
    return [r for r in rows if (r.get("arm") == "held") == held]


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    # the draw itself: rate, eligibility, determinism
    os.environ.pop("TOKEN_COACH_NO_HOLDOUT", None)
    draws = [L.held_back(f"session-{i}", "ctx85", "overrun_share") for i in range(1000)]
    rate = sum(draws) / len(draws)
    check(f"about 1 in 5 graded tips is held ({rate:.1%} of 1000)", 0.16 <= rate <= 0.24)
    check("the first 100 hold between 10 and 30", 10 <= sum(draws[:100]) <= 30)
    check("a safety ask is never held",
          not any(L.held_back(f"s{i}", "ask:human-in-the-loop", "overrun_share") for i in range(500)))
    check("the high-stakes missing-parts check is never held",
          not any(L.held_back(f"s{i}", "gaps", "overrun_share") for i in range(500)))
    check("ungraded advice is never held",
          not any(L.held_back(f"s{i}", "ctx85", m) for i in range(500) for m in (None, "none")))
    check("the same session and tip always draw the same way",
          all(L.held_back(f"session-{i}", "ctx85", "overrun_share") == d for i, d in enumerate(draws[:200])))

    # end to end through the real hook: find one session drawn held, one shown
    held_sid = next(f"session-{i}" for i, d in enumerate(draws) if d)
    shown_sid = next(f"session-{i}" for i, d in enumerate(draws) if not d)
    h = home()
    tp = transcript(h, held_sid, 170000)
    first = say(h, held_sid, "carry on with the refactor", tp)
    check("a held tip is not shown", "context" not in first.lower())
    check("it is logged as held", len(ledger(h, held=True)) == 1)
    second = say(h, held_sid, "carry on with the refactor", tp)
    check("and never redrawn later in the session", "85%" not in second and len(ledger(h, held=True)) == 1)
    tp2 = transcript(h, shown_sid, 170000)
    shown = say(h, shown_sid, "carry on with the refactor", tp2)
    check("a tip not drawn is shown as before", "handoff" in shown)
    check("and logged as fired", any(r.get("arm") == "fired" for r in ledger(h)))

    # a held tip is not advice the user received, for any reader
    sys.path.insert(0, SCRIPTS)
    r = subprocess.run([sys.executable, "-c",
                        "import roi_ledger as R, json; print(json.dumps([len(R.load_ledger()), "
                        "len(R.load_ledger(include_held=True))]))"],
                       cwd=SCRIPTS, env=env_for(h), capture_output=True, text=True).stdout
    shown_n, all_n = json.loads(r)
    check("readers see only shown tips; the proof analysis can ask for both",
          shown_n == 1 and all_n == 2)

    # the switch
    h2 = home(holdout=False)
    check("holdout off: nothing is ever held",
          not any(subprocess.run([sys.executable, "-c",
                                  f"import live_advisor as L; print(L.held_back('session-{i}', 'ctx85', 'overrun_share'))"],
                                 cwd=SCRIPTS, env=env_for(h2), capture_output=True, text=True
                                 ).stdout.strip() == "True"
                  for i, d in enumerate(draws[:40]) if d))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
