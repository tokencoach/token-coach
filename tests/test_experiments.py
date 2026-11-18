#!/usr/bin/env python3
"""Experiments: one change at a time, graded against the repo's own sessions.

Runs each scenario in a child process with a throwaway HOME, because the
ledger and history paths are fixed when the modules import.

  python3 tests/test_experiments.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PROJ = "-Users-x-repo-a"
DAY = 86400.0


def write_history(home, rows):
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "history.jsonl"), "a") as f:
        for i, (ts, read_share) in enumerate(rows):
            f.write(json.dumps({
                "session_id": f"s{ts:.0f}-{i}", "logged_at": datetime.fromtimestamp(ts).isoformat(),
                "project": PROJ, "read_share": read_share, "cost": 2.0, "prompt": 400_000,
                "models": {"claude-sonnet-5": 2.0}, "end_context": 50_000, "window": 200_000,
                "calls": 20, "out_tokens": 5_000}) + "\n")


CHILD = r'''
import json, sys, time
sys.path.insert(0, ROOT + "/scripts")
import personal as P
import voice_lint as V
now = NOW
out = {}
cands = P.candidates(PROJ, now)
out["cand_ids"] = [n["id"] for _, n, _, _ in cands]
out["offer"] = P.offer(PROJ, now) is not None
if SCENARIO == "setaside":
    print(json.dumps(out)); sys.exit(0)
node = cands[0][1]["id"]
out["node"] = node
off = P.offer_message(PROJ, cands[0])
out["offer_lint"] = V.check(off, "")[1]
a, err = P.start(PROJ, node, now)
out["started"] = bool(a) and err is None
out["second_start_refused"] = P.start(PROJ, node, now)[0] is None
out["offer_while_running"] = P.offer(PROJ, now) is not None
out["early"] = P.advance(PROJ, now + 5 * 86400) is None
done = P.advance(PROJ, now + LATER * 86400)
out["outcome"] = done and done.get("outcome")
if done:
    out["result_lint"] = V.check(P.result_message(PROJ, done), "")[1]
P.mark_offered(PROJ, now + LATER * 86400)
out["offer_again_same_week"] = P.offer(PROJ, now + (LATER + 2) * 86400) is not None
c2 = P.candidates(PROJ, now + (LATER + 8) * 86400)
out["same_node_not_reoffered"] = node not in [n["id"] for _, n, _, _ in c2]
import insight_nudge as N
state = {"told_grades": []}
msg = N.closed_loop(state)
out["closed_loop_skips_experiment"] = not (msg and "experiment:" in msg)
print(json.dumps(out))
'''


def run(scenario, after_share=None, later=15, setaside=False):
    home = tempfile.mkdtemp(prefix="cto-exp-")
    try:
        now = 1_800_000_000.0
        write_history(home, [(now - (13 - 2 * i) * DAY, 0.40) for i in range(6)])   # baseline 40%
        if after_share is not None:
            write_history(home, [(now + (1 + 2 * i) * DAY, after_share) for i in range(6)])
        if setaside:
            base = os.path.join(home, ".claude", "token-coach")
            aside = {n: now + 99 * DAY for n in ("cache-warmth", "cache-lifetime", "files-api",
                                                    "repeated-context", "prompt-caching")}
            json.dump({"_set_aside": {"user": aside}}, open(os.path.join(base, "knowledge_weights.json"), "w"))
        code = (f"ROOT={ROOT!r}\nPROJ={PROJ!r}\nNOW={now!r}\nLATER={later!r}\n"
                f"SCENARIO={scenario!r}\n" + CHILD)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env=dict(os.environ, HOME=home), timeout=120)
        if r.returncode != 0:
            return {"error": r.stderr[-800:]}
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(home, ignore_errors=True)


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    kept = run("kept", after_share=0.95)
    if "error" in kept:
        print(kept["error"])
        return 1
    check("a repo with room gets a candidate on its metric", kept["cand_ids"] and kept["offer"])
    check("the offer passes the voice rules", kept["offer_lint"] == [])
    check("starting works, and a second start in the same repo is refused",
          kept["started"] and kept["second_start_refused"])
    check("no new offer while one is running", not kept["offer_while_running"])
    check("not graded before its two weeks are up", kept["early"])
    check("40% -> 95% cache share: kept", kept["outcome"] == "kept")
    check("the result passes the voice rules", kept.get("result_lint") == [])
    check("at most one offer a week", not kept["offer_again_same_week"])
    check("the same experiment is not re-offered in that repo soon", kept["same_node_not_reoffered"])
    check("the session-start loop does not announce it twice", kept["closed_loop_skips_experiment"])

    flat = run("dropped", after_share=0.42)
    check("40% -> 42%: set down, not kept", flat.get("outcome") == "dropped")
    check("the set-down result passes the voice rules", flat.get("result_lint") == [])

    none = run("ungraded", after_share=None, later=29)
    check("no sessions afterwards: closed as not judged after four weeks", none.get("outcome") == "ungraded")
    check("the not-judged message passes the voice rules", none.get("result_lint") == [])

    aside = run("setaside", setaside=True)
    check("techniques set aside for the user are never offered",
          not any(n in aside.get("cand_ids", []) for n in ("cache-warmth", "cache-lifetime")))

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    if bad:
        print(json.dumps({"kept": kept, "flat": flat, "none": none, "aside": aside}, indent=1)[:2500])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
