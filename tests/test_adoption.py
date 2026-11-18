#!/usr/bin/env python3
"""Adoption tests: did the user act on the tip? Read the same way for shown and
held-back tips, from fixture transcripts shaped like real ones.

  python3 tests/test_adoption.py      exit 1 on any failure
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
OLD = time.time() - 3 * 86400          # long settled
T = OLD


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def prompt(t, text="carry on"):
    return {"type": "user", "timestamp": iso(t), "message": {"role": "user", "content": text}}


def command(t, name):
    return {"type": "user", "timestamp": iso(t),
            "message": {"role": "user", "content": f"<command-name>{name}</command-name>\n"}}


def assistant(t, effort="high", tool=None):
    content = [{"type": "tool_use", "name": tool[0], "input": tool[1]}] if tool else []
    return {"type": "assistant", "timestamp": iso(t), "effort": effort,
            "message": {"model": "claude-opus-5-5", "content": content}}


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    home = tempfile.mkdtemp(prefix="cto-adopt-")
    proj = os.path.join(home, ".claude", "projects", "-p")
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(proj)
    os.makedirs(base)

    def session(sid, records):
        with open(os.path.join(proj, f"{sid}.jsonl"), "w") as f:
            for r in records:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")

    ledger = []

    def tip(rid, sid, key, arm, ts=T, node=None, kind="context"):
        ledger.append({"id": rid, "ts": ts, "kind": kind, "metric": "overrun_share",
                       "message": "x", "session_id": sid, "arm": arm, "key": key, "node": node})

    # shown 85% tip, then /compact: acted
    session("a", [prompt(T - 60), assistant(T - 50), prompt(T + 10), command(T + 20, "/compact")]
            + [prompt(T + 30 + i) for i in range(11)])
    tip("r1", "a", "ctx85", "fired")
    # held 85% tip, nothing done for 11 prompts: not acted
    session("b", [prompt(T - 60), assistant(T - 50)] + [prompt(T + 10 + i) for i in range(11)])
    tip("r2", "b", "ctx85", "held")
    # right-size tip, then a turn at lower effort: acted
    session("c", [prompt(T - 60), assistant(T - 50, "high"), prompt(T + 10), assistant(T + 20, "medium")]
            + [prompt(T + 30 + i) for i in range(11)])
    tip("r3", "c", "rightsize", "fired")
    # handoff written, then the session stops and a new one opens 5 minutes later: acted
    session("d", [prompt(T - 60), assistant(T - 50), prompt(T + 10),
                  assistant(T + 20, tool=("Write", {"file_path": "/x/HANDOFF.md"}))])
    session("d2", [prompt(T + 20 + 300)])
    tip("r4", "d", "ctx85", "fired")
    # /clear leaves no record: session stops, new one 5 minutes later: restart counts
    session("e", [prompt(T - 60), assistant(T - 50), prompt(T + 10)])
    session("e2", [prompt(T + 10 + 300)])
    tip("r5", "e", "ctx70", "held")
    # the window is still open: a recent tip with few prompts after it is not decided
    now = time.time()
    session("f", [prompt(now - 60), assistant(now - 50), prompt(now - 10)])
    tip("r6", "f", "ctx85", "fired", ts=now - 30)
    # a tip with nothing observable to do is never decided
    session("g", [prompt(T - 60)] + [prompt(T + 10 + i) for i in range(11)])
    tip("r7", "g", "tech:prompt-spec", "fired", node="prompt-spec", kind="technique")
    # a subagent tip followed by an Agent call: acted
    session("h", [prompt(T - 60), prompt(T + 10), assistant(T + 20, tool=("Agent", {}))]
            + [prompt(T + 30 + i) for i in range(11)])
    tip("r8", "h", "ctx50", "fired")

    with open(os.path.join(base, "ledger.jsonl"), "w") as f:
        for r in ledger:
            f.write(json.dumps(r) + "\n")

    env = dict(os.environ, HOME=home)
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "adoption.py"), "sweep", "30"],
                   env=env, capture_output=True, text=True)
    out = {}
    path = os.path.join(base, "adoption.jsonl")
    if os.path.exists(path):
        out = {json.loads(x)["id"]: json.loads(x) for x in open(path)}

    check("a /compact after an 85% tip counts as acting on it", out.get("r1", {}).get("adopted") is True)
    check("a held tip with nothing done reads as not acted on",
          out.get("r2", {}).get("adopted") is False and out["r2"]["arm"] == "held")
    check("lower reasoning effort after a right-size tip counts", out.get("r3", {}).get("adopted") is True)
    check("a HANDOFF.md write counts", "handoff" in out.get("r4", {}).get("seen", []))
    check("a stop then a fresh session within 30 minutes reads as /clear",
          out.get("r5", {}).get("adopted") is True and "restart" in out["r5"]["seen"])
    check("a window still open is not decided yet", "r6" not in out)
    check("a tip with nothing observable is never decided", "r7" not in out)
    check("an Agent call after a subagent tip counts", out.get("r8", {}).get("adopted") is True)

    # a second sweep never decides anything twice
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "adoption.py"), "sweep", "30"],
                   env=env, capture_output=True, text=True)
    lines = open(path).read().splitlines() if os.path.exists(path) else []
    check("sweeping again appends nothing", len(lines) == len(out))

    # the comparison: 30 of 100 shown vs 10 of 100 held is a real difference
    sys.path.insert(0, SCRIPTS)
    import adoption as A
    rows = ([{"arm": "fired", "adopted": i < 30} for i in range(100)]
            + [{"arm": "held", "adopted": i < 10} for i in range(100)])
    c = A.compare(rows)
    check("compare: 30% shown vs 10% held is +20 points, interval above zero",
          abs(c["difference"]["value"] - 0.20) < 1e-9 and c["difference"]["low"] > 0)
    c = A.compare([{"arm": "fired", "adopted": i < 3} for i in range(10)]
                  + [{"arm": "held", "adopted": i < 2} for i in range(10)])
    check("compare: 3 of 10 vs 2 of 10 is too close to call",
          c["difference"]["low"] < 0 < c["difference"]["high"])

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
