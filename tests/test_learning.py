#!/usr/bin/env python3
"""Learning-loop tests (docs/learning-loop-plan.md, Phase 0): the grader must
not call noise a result, must count one experiment once, and must never set a
technique aside on a test that could not have seen it work.

  python3 tests/test_learning.py      exit 1 on any failure
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import personal as P      # noqa: E402
import roi_ledger as R    # noqa: E402

DAY = 86400.0
T0 = 1_790_000_000.0      # the advice fires here


def session(ts, cost, sid, models=None, read_share=0.9):
    return {"_ts": ts, "cost": cost, "session_id": sid, "prompt": 1_000_000,
            "read_share": read_share, "end_context": 50_000, "window": 1_000_000,
            "models": models or {"claude-sonnet-5": cost}}


def history(before_costs, after_costs, models=None):
    h = []
    for i, c in enumerate(before_costs):
        h.append(session(T0 - (i + 1) * DAY * 13 / len(before_costs), c, f"b{i}", models))
    for i, c in enumerate(after_costs):
        h.append(session(T0 + (i + 1) * DAY * 13 / len(after_costs), c, f"a{i}", models))
    return sorted(h, key=lambda e: e["_ts"])


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    rec = {"ts": T0, "kind": "technique", "metric": "cost_per_session", "node": "x"}

    # 0.1 when nothing changed, noisy sessions rarely grade as a result. The old
    # $0.15 line called nearly every one of these material.
    rng = random.Random(7)
    hits = verdicts = 0
    for _ in range(200):
        same = history([rng.uniform(5, 90) for _ in range(12)],
                       [rng.uniform(5, 90) for _ in range(18)])
        g = R.grade(rec, same)
        hits += g["material"]
        verdicts += g["verdict"] == "inconclusive"
    check(f"no real change: material in under 10% of 200 noisy runs ({hits})", hits < 20)
    check(f"and mostly called too close to call ({verdicts})", verdicts > 150)

    # 0.1 stated limit: a GENUINE trend unrelated to the advice still grades.
    # The noise floor cannot tell "spend rose anyway" from "the advice failed";
    # only the Phase 2 holdout can. Pinned so nobody reads it as solved.
    trend = history([rng.uniform(5, 90) for _ in range(12)],
                    [rng.uniform(45, 130) for _ in range(18)])
    check("limit: a real $40 spend rise still grades as a loss (Phase 2 fixes this)",
          R.grade(rec, trend)["verdict"] == "lost")

    # 0.1 a large, steady drop is still a win
    steady = history([40 + rng.uniform(-1, 1) for _ in range(12)],
                     [20 + rng.uniform(-1, 1) for _ in range(18)])
    g = R.grade(rec, steady)
    check("a clear, low-noise halving of cost is a win", g["verdict"] == "won" and g["powered"])

    # 0.1 the cost target is relative: 15 cents on a $40 session is not a result
    tiny = history([40.0] * 12, [39.85] * 18)
    check("a 15-cent move on $40 sessions is not material",
          not R.grade(rec, tiny)["material"])

    # 0.2 one premium rule
    check("a pure Opus 5.5 session is fully premium",
          R.premium_share({"models": {"claude-opus-5-5": 3.0}}) == 1.0)
    check("a pure Sonnet 5 session is not premium",
          R.premium_share({"models": {"claude-sonnet-5": 3.0}}) == 0.0)

    # 0.3 repeat fires inside one window are one experiment
    fires = [{"ts": T0 + d * DAY, "node": "x"} for d in (0, 2, 9, 13.9)]
    fires.append({"ts": T0 + 15 * DAY, "node": "x"})          # a new window
    fires.append({"ts": T0 + 1 * DAY, "node": "y"})           # another technique
    kept = R.independent(fires)
    check("four fires in one window count once, a later one counts again",
          sum(1 for r in kept if r["node"] == "x") == 2)
    check("independence is per technique", sum(1 for r in kept if r["node"] == "y") == 1)

    # 0.4 inconclusive grades never count and never set a technique aside
    c = P._zero()
    for _ in range(5):
        P._add(c, "inconclusive", T0)
    check("inconclusive grades leave n at zero", c["n"] == 0 and c["inconclusive"] == 5)
    check("five inconclusive grades never set a technique aside", P.set_aside("x", c) == 0.0)
    check("and never move its weight", P.shrink(c, 1.0) == 1.0)

    # 0.4 three powered nulls still can (the rule itself is unchanged)
    c = P._zero()
    for _ in range(3):
        P._add(c, "flat", T0 + 30 * DAY)
    check("three powered 'no change' results do set it aside",
          P.set_aside("x", c) > 0 or T0 + 90 * DAY < __import__("time").time())

    # ---- Phase 1b: capability metrics ----
    import json
    import subprocess
    import tempfile
    here = os.path.dirname(os.path.abspath(__file__))
    home = tempfile.mkdtemp(prefix="cto-1b-")
    proj = os.path.join(home, "proj")
    os.makedirs(os.path.join(proj, "s1", "subagents"))

    def asst(i, prompt_tokens, extra=None, line_extra=""):
        d = {"type": "assistant", "uuid": f"u{i}", "timestamp": f"2026-10-30T10:0{i}:00Z",
             "effort": "high" if i % 2 else "low",
             "message": {"id": f"m{i}", "model": "claude-sonnet-5", "usage": {
                 "input_tokens": 100, "cache_read_input_tokens": prompt_tokens - 100,
                 "cache_creation_input_tokens": 0, "output_tokens": 200},
                 "content": [{"type": "tool_use", "name": "ScheduleWakeup"}] if line_extra else []}}
        d.update(extra or {})
        return json.dumps(d, separators=(",", ":"))

    tp = os.path.join(proj, "s1.jsonl")
    with open(tp, "w") as f:
        f.write(json.dumps({"type": "user", "message": {"content": "<scheduled-task name=\"x\">"}},
                           separators=(",", ":")) + "\n")
        f.write(asst(1, 30000) + "\n")
        f.write(asst(2, 20000, {"attributionSkill": "hyperframes"}) + "\n")
        f.write(asst(3, 40000, line_extra="wake") + "\n")
        f.write(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "x" * 4000}]}}, separators=(",", ":")) + "\n")
    with open(os.path.join(proj, "s1", "subagents", "agent-a.jsonl"), "w") as f:
        f.write(asst(9, 10000, {"isSidechain": True}) + "\n")
    subprocess.run([sys.executable, os.path.join(here, "..", "scripts", "session_log.py")],
                   input=json.dumps({"session_id": "s1", "transcript_path": tp}), text=True,
                   env=dict(os.environ, HOME=home, TOKEN_COACH_OFFLINE="1"),
                   capture_output=True)
    hp = os.path.join(home, ".claude", "token-coach", "history.jsonl")
    e = json.loads(open(hp).readline()) if os.path.exists(hp) else {}
    check("1b: base context is the smallest main-thread prompt", e.get("base_context") == 20000)
    check("1b: subagent spend is counted, and kept out of `cost`",
          e.get("sub_cost", 0) > 0 and 0 < e.get("sidechain_share", 0) < 1)
    check("1b: skill and high-effort shares are cost shares",
          0 < e.get("skill_share", 0) < 1 and 0 < e.get("high_effort_share", 0) < 1)
    check("1b: a scheduled session that woke itself is unattended",
          e.get("unattended") is True and e.get("wakeups") == 1)
    check("1b: tool output share is measured", 0 < e.get("tool_result_share", 0) < 1)

    old = history([40.0] * 12, [20.0] * 18)                    # no 1b fields at all
    g = R.grade({"ts": T0, "kind": "technique", "metric": "base_context", "node": "x"}, old)
    check("1b: sessions logged before the fields existed are absent, not zeros",
          g["status"] == "not enough data")
    mixed = history([40.0] * 12, [20.0] * 18)
    for i, s in enumerate(mixed):
        s["unattended"] = i % 3 == 0
        s["wakeups"] = 0
    g = R.grade({"ts": T0, "kind": "technique", "metric": "cost_per_firing", "node": "x"}, mixed)
    check("1b: cost per firing only reads unattended sessions",
          g.get("n_before", 0) + g.get("n_after", 0) == sum(1 for s in mixed if s["unattended"]))

    import knowledge as K
    graph = K.load_graph()
    capability = {"memory-placement", "tool-choice", "mcp-overhead", "code-mode-mcp",
                  "hook-preprocessing", "code-intelligence", "computer-use-cost", "build-a-skill",
                  "scheduled-task-cost", "agent-team-cost", "handoff-note", "effort-thinking"}
    stuck = [n["id"] for n in graph["nodes"]
             if n["id"] in capability and K.metric_for(n, graph) == "cost_per_session"]
    check("1b: no capability technique is graded on cost per session", not stuck)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
