#!/usr/bin/env python3
"""The personal model: weights are a pure function of evidence, learned per
project, and advice that keeps not helping is set aside, never safety advice.

  python3 tests/test_personal.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import personal as P  # noqa: E402
import knowledge as K  # noqa: E402


def c(wins=0, losses=0, flat=0, age_days=1):
    n = wins + losses + flat
    return {"n": n, "wins": wins, "losses": losses, "flat": flat,
            "last_ts": time.time() - age_days * 86400}


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    # -- shrinkage maths: (n * w_local + 5 * prior) / (n + 5)
    check("no evidence keeps the prior", P.shrink(c(), 1.0) == 1.0)
    check("one win nudges, it does not jump (7/6 = 1.167)", P.shrink(c(wins=1), 1.0) == 1.167)
    check("three wins = 1.375", P.shrink(c(wins=3), 1.0) == 1.375)
    check("three losses = 0.812 (6.5/8)", P.shrink(c(losses=3), 1.0) == 0.812)
    check("evidence never leaves 0.5 to 2.0", 0.5 <= P.shrink(c(wins=500), 1.0) <= 2.0
          and 0.5 <= P.shrink(c(losses=500), 1.0) <= 2.0)
    check("a project shrinks toward the user level, not 1.0",
          P.shrink(c(), 1.4) == 1.4 and P.shrink(c(wins=1), 1.4) < P.shrink(c(wins=1), 2.0))

    # -- set aside
    check("three tries, no gain: set aside", P.set_aside("cache-warmth", c(flat=3)) > time.time())
    check("one gain in three: kept", P.set_aside("cache-warmth", c(wins=1, flat=2)) == 0)
    check("two tries is too few to judge", P.set_aside("cache-warmth", c(flat=2)) == 0)
    check("tried again after 60 days", P.set_aside("cache-warmth", c(flat=5, age_days=61)) == 0)
    check("safety advice is never set aside",
          P.set_aside("human-in-the-loop", c(flat=9)) == 0 and P.set_aside("verification-first", c(losses=9)) == 0)

    # -- weights_for: project overrides user; set aside reads as 0
    now = time.time()
    data = {"prompt-spec": 1.375, "cache-warmth": 1.0, "files-api": 1.167,
            "_projects": {"-repo-a": {"prompt-spec": 1.6}},
            "_set_aside": {"user": {"cache-warmth": now + 9999},
                           "-repo-a": {"files-api": now + 9999},
                           "-repo-b": {"files-api": now - 10}}}
    wa, wb, wn = P.weights_for("-repo-a", data), P.weights_for("-repo-b", data), P.weights_for(None, data)
    check("project weight overrides the user weight", wa["prompt-spec"] == 1.6 and wn["prompt-spec"] == 1.375)
    check("set aside for the user applies in every project", wa["cache-warmth"] == 0 and wb["cache-warmth"] == 0)
    check("set aside in one repo only affects that repo", wa["files-api"] == 0 and wb["files-api"] == 1.167)
    check("an expired set-aside is ignored", wb["files-api"] > 0)

    # -- the resolver skips a set-aside technique and says why
    g = K.load_graph()
    r = K.resolve("my cache keeps going cold and every turn costs a fortune",
                  {"cache-warmth": 0.0, "cache-lifetime": 0.0}, {}, g)
    top = [n["id"] for _, _, _, n, _ in r["top"]]
    reasons = {n["id"]: why for n, why in r["suppressed"]}
    check("resolver drops set-aside techniques from the ranking", "cache-warmth" not in top)
    check("resolver gives the reason", "set aside" in reasons.get("cache-warmth", ""))

    # -- an experiment's "after" window ignores a session that spans its start
    st = 1_000_000.0
    check("a session spanning the start is excluded from the after window",
          P.spans({"_ts": st + 3600, "duration_s": 7200}, st))
    check("sessions wholly before or after the start are kept",
          not P.spans({"_ts": st - 10, "duration_s": 600}, st)
          and not P.spans({"_ts": st + 7200, "duration_s": 3600}, st))

    # -- project keys match Claude Code's folder keys
    check("project key matches Claude Code's encoding",
          P.project_key("/Users/x/My Side Project") == "-Users-x-My-Side-Project"
          and P.key_from_transcript("/h/.claude/projects/-Users-x-repo/abc.jsonl") == "-Users-x-repo")

    # -- learn() is a pure function of the evidence, and the CLI is project-aware
    tmp = tempfile.mkdtemp(prefix="cto-personal-")
    try:
        home = os.path.join(tmp, ".claude", "token-coach")
        os.makedirs(home)
        orig_path, orig_collect = P.WEIGHTS_PATH, P.collect_evidence
        P.WEIGHTS_PATH = os.path.join(home, "knowledge_weights.json")
        ev = {"prompt-spec": {"user": c(wins=3), "projects": {"-repo-a": c(wins=2)}},
              "cache-warmth": {"user": c(flat=13), "projects": {}}}
        P.collect_evidence = lambda: json.loads(json.dumps(ev))
        a = P.learn(quiet=True)
        b = P.learn(quiet=True)
        strip = lambda d: {k: v for k, v in d.items() if k != "_updated"}
        check("learning twice gives the same weights", strip(a) == strip(b))
        check("learned project weight sits between user level and evidence",
              a["prompt-spec"] < a["_projects"]["-repo-a"]["prompt-spec"] <= 2.0)
        P.WEIGHTS_PATH, P.collect_evidence = orig_path, orig_collect

        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "knowledge.py"), "resolve",
                              "my cache keeps going cold and every turn costs a fortune", "--json",
                              "--project", "-repo-a"],
                             capture_output=True, text=True, env=dict(os.environ, HOME=tmp))
        j = json.loads(out.stdout)
        check("CLI resolve uses the learned weights and reports the set-aside reason",
              any(s["id"] == "cache-warmth" and "set aside" in s["reason"] for s in j["suppressed"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
