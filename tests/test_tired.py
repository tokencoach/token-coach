#!/usr/bin/env python3
"""A technique tip that keeps being shown and passed over rests, instead of
repeating word for word every session (seen on a real install: 79 sessions,
acted on twice). Runs in a throwaway HOME.

  python3 tests/test_tired.py      exit 1 on any failure
"""
import importlib
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    home = tempfile.mkdtemp()
    os.environ["HOME"] = home
    import live_advisor as L
    L = importlib.reload(L)
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(base)
    now = time.time()
    key = "tech:prompt-spec"

    def write(ledger, adoption=()):
        with open(os.path.join(base, "ledger.jsonl"), "w") as f:
            for r in ledger:
                f.write(json.dumps(r) + "\n")
        with open(os.path.join(base, "adoption.jsonl"), "w") as f:
            for a in adoption:
                f.write(json.dumps(a) + "\n")

    def row(i, sid, days_ago=1, arm="fired", k=key):
        return {"id": f"id{i}", "ts": now - days_ago * 86400, "key": k, "arm": arm, "session_id": sid}

    check("no ledger: not tired", not L.tired(key, now))
    write([row(1, "a"), row(2, "b")])
    check("two sessions: not tired yet", not L.tired(key, now))
    write([row(1, "a"), row(2, "b"), row(3, "c")])
    check("three sessions, never acted on: tired", L.tired(key, now))
    write([row(1, "a"), row(2, "a"), row(3, "a"), row(4, "b")])
    check("many showings in two sessions: not tired", not L.tired(key, now))
    write([row(1, "a"), row(2, "b"), row(3, "c")], [{"id": "id2", "adopted": True}])
    check("acted on once: not tired", not L.tired(key, now))
    write([row(1, "a"), row(2, "b"), row(3, "c")], [{"id": "id2", "adopted": False}])
    check("decided and not acted on: tired", L.tired(key, now))
    write([row(1, "a"), row(2, "b"), row(3, "c", arm="held")])
    check("held-back draws do not count as shown", not L.tired(key, now))
    write([row(1, "a", 40), row(2, "b", 35), row(3, "c")])
    check("old showings fall out of the window, so the tip returns", not L.tired(key, now))
    write([row(1, "a", k="tech:other"), row(2, "b", k="tech:other"), row(3, "c", k="tech:other")])
    check("another tip's history does not rest this one", not L.tired(key, now))
    with open(os.path.join(base, "ledger.jsonl"), "w") as f:
        f.write("not json\n" + json.dumps(row(1, "a")) + "\n{broken\n")
    check("a damaged ledger line is skipped, not fatal", not L.tired(key, now))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
