#!/usr/bin/env python3
"""Render every message CTO can send, and check each against the voice.

The voice (docs/problem-and-voice.md) only holds if drift is caught, so this
renders the real messages from the real code, in a throwaway home directory,
across the situations that trigger them, and runs voice_lint on each:

  in session     the irreversible-step pause, three context levels, a cache
                 miss, the caching note, prompt gaps, a technique, a redo
  session start  welcome, spend spike, cache miss, loop closed (helped and
                 not), the long session
  digest         every headline and action, and "went right"
  verdicts       did it pay off (all four), plan advice (all seven)
  journey        each stage's action, and each blocker
  techniques     every fix in the corpus, as the advisor reads it out
  experiments    the offer for every eligible technique, and all three results

  voice_check.py           summary; exit 1 if any message fails
  voice_check.py --list    every rendered message as JSON lines
  voice_check.py --fails   only the failures, with what the user would read
"""
import json
import os
import subprocess
import sys
import tempfile
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def render_hooks(home):
    """In-session messages, from the real hook, in a scratch home."""
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(base, exist_ok=True)
    env = dict(os.environ, HOME=home, TOKEN_COACH_NO_HOLDOUT="1")   # lint what a shown tip says
    env.pop("TOKEN_COACH_QUIET", None)
    hook = os.path.join(HERE, "live_advisor.py")

    def tr(sid, model, cr, cw=1000):
        p = os.path.join(home, f"{sid}.jsonl")
        with open(p, "w") as f:
            f.write(json.dumps({"type": "assistant", "message": {"model": model, "usage": {
                "input_tokens": 1000, "cache_read_input_tokens": cr,
                "cache_creation_input_tokens": cw, "output_tokens": 500}}}) + "\n")
        return p

    def run(sid, prompt, tp=None):
        d = {"session_id": sid, "prompt": prompt, "cwd": home}
        if tp:
            d["transcript_path"] = tp
        o = subprocess.run([sys.executable, hook], input=json.dumps(d),
                           capture_output=True, text=True, env=env).stdout.strip()
        return json.loads(o)["hookSpecificOutput"]["additionalContext"] if o else None

    risky = "drop the users table in prod tonight, paying customers are live"
    out = [("session: irreversible pause", "safety", run("a", risky)),
           ("session: prompt gaps", "", run("a", risky)),
           ("session: context 85%", "", run("b", "carry on", tr("b", "claude-haiku-4-5", 170000))),
           ("session: context 70%", "", run("c", "carry on", tr("c", "claude-haiku-4-5", 142000))),
           ("session: context 50%", "", run("d", "carry on", tr("d", "claude-haiku-4-5", 101000))),
           ("session: cache miss", "", run("e", "carry on", tr("e", "claude-haiku-4-5", 10000, 150000)))]
    t = tr("f", "claude-sonnet-5", 500000)
    for _ in range(9):
        run("f", "ok next", t)
    out.append(("session: caching note", "positive", run("f", "keep going", t)))
    out.append(("session: technique", "", run(
        "g", "how should I structure my prompt caching so repeated context is cheaper across "
             "a long refactor session")))
    # a redo: the second one in a session names the fix, one for each kind of fix
    for sid, redo2 in (("r1", "no, still failing with the same error"),
                       ("r2", "no, that is not what I meant at all"),
                       ("r3", "no, look at src/app.py for the header")):
        run(sid, "build the signup form with email and password fields")
        run(sid, "no, that's wrong")
        out.append((f"session: redo ({sid})", "", run(sid, redo2)))
    return out


def render_session_start(home):
    """Session-start messages, from the real hook, one situation per home."""
    import time
    hook = os.path.join(HERE, "insight_nudge.py")
    out = []

    def run(label, kind, history, state, prep=None):
        h = tempfile.mkdtemp(dir=home)
        base = os.path.join(h, ".claude", "token-coach")
        os.makedirs(base)
        with open(os.path.join(base, "history.jsonl"), "w") as f:
            for e in history:
                f.write(json.dumps(e) + "\n")
        with open(os.path.join(base, "state.json"), "w") as f:
            json.dump(state, f)
        env = dict(os.environ, HOME=h)
        env.pop("TOKEN_COACH_QUIET", None)
        code = prep or ""
        o = subprocess.run([sys.executable, "-c",
                            f"import sys; sys.path.insert(0, {HERE!r})\n{code}\n"
                            f"import insight_nudge as N\nN.main()"],
                           input="{}", capture_output=True, text=True, env=env).stdout.strip()
        out.append((label, kind, o or None))

    from datetime import datetime, timedelta
    now = datetime.now()

    def day(n, cost, **kw):
        e = {"session_id": f"s{n}-{cost}", "logged_at": (now - timedelta(days=n)).isoformat(),
             "cost": cost, "prompt": 50_000, "read_share": 0.95, "end_context": 20_000,
             "window": 200_000}
        e.update(kw)
        return e

    old = {"welcomed": 1, "share_asked": 1, "last_nudge_ts": time.time() - 2 * 86400,
           "last_weekly_ts": time.time(), "told_grades": []}
    run("start: welcome", "", [], {})
    run("start: ask to share", "", [], {k: v for k, v in old.items() if k != "share_asked"})
    run("start: spend spike", "", [day(1, 40.0)] + [day(n, 8.0) for n in range(2, 7)], old)
    run("start: cache miss", "", [day(2, 5.0), day(1, 5.0, prompt=400_000, read_share=0.3)], old)
    run("start: long session", "", [day(2, 5.0), day(1, 5.0, end_context=180_000)], old)
    fake = ("import roi_ledger as R\n"
            "R.load_ledger = lambda: [{'id': 'x1', 'ts': __import__('time').time() - 86400,"
            " 'message': 'compact at the next checkpoint', 'metric': 'overrun_share'}]\n"
            "R.grade = lambda rec, hist: {GRADE}\n")
    helped = "{'status': 'graded', 'material': True, 'moved': 0.2, 'metric': 'overrun_share', 'before': 0.4, 'after': 0.1}"
    flat = "{'status': 'graded', 'material': False, 'moved': 0.0, 'metric': 'overrun_share', 'before': 0.4, 'after': 0.4}"
    hist = [day(2, 5.0), day(1, 5.0)]
    run("start: loop closed, helped", "positive", hist, old, fake.replace("{GRADE}", helped))
    run("start: loop closed, no change", "positive", hist, old, fake.replace("{GRADE}", flat))
    return out


class A:
    """Just enough of a week for the digest's headline logic."""
    def __init__(self, cost, calls, read_share=0.97, prompt=None, side_cost=0.0):
        self.cost, self.calls, self.read_share = cost, calls, read_share
        self.prompt = prompt if prompt is not None else calls * 300_000
        self.side_cost = side_cost


def render_digest():
    import weekly_digest as W
    mix = {"this": 0.5, "last": 0.5}
    cases = {
        "digest: verified saving": (A(100, 500), A(120, 500), 2, 3.0, 4.0),
        "digest: cache below 70%": (A(100, 500, 0.5), A(100, 500), 0, 0, 0),
        "digest: pricier calls": (A(200, 500, prompt=500 * 400_000), A(100, 500), 0, 0, 0),
        "digest: cheaper calls": (A(60, 500, prompt=500 * 200_000), A(100, 500), 0, 0, 0),
        "digest: more work, some pricier": (A(200, 700), A(100, 500), 0, 0, 0),
        "digest: more work": (A(140, 700), A(100, 500), 0, 0, 0),
        "digest: flat total, pricier calls": (A(105, 350, prompt=350 * 400_000), A(100, 500), 0, 0, 0),
        "digest: calm week": (A(100, 500), A(100, 500), 0, 0, 0),
    }
    out = []
    for label, (t, l, wins, lo, hi) in cases.items():
        line, action = W.headline(t, l, W.decompose(t, l), wins, lo, hi, mix)
        kind = "positive" if ("calm" in label or "saving" in label or "cheaper" in label) else ""
        out.append((label, kind, f"{line} Do: {action}"))
    g = W.went_right(A(80, 500, 0.95, side_cost=10), A(100, 500))
    out.append(("digest: went right", "positive", g))
    return out


def render_verdicts():
    import value_report as V
    import plan_advisor as P
    out = []
    base = {"wins": 0, "saving_lo": 0.0, "saving_hi": 0.0, "own_cost": 0.02, "made": 5,
            "gradeable": 5, "no_headroom": 5}
    for label, over in [("worth it", {"wins": 2, "saving_lo": 12.0, "saving_hi": 15.0}),
                        ("too close", {"wins": 1, "saving_lo": 0.01}),
                        ("nothing to judge", {"made": 0, "gradeable": 0, "no_headroom": 0}),
                        ("not yet", {})]:
        v, line = V.verdict(dict(base, **over))
        out.append((f"verdict: {label}", "positive" if label != "not yet" else "", line))
    for label, pts, pay, api in [("keep", 600, 100, False), ("downgrade", 30, 100, False),
                                 ("looks right", 120, 100, False), ("tell me", 300, None, False),
                                 ("switch", 900, None, True), ("compare", 80, None, True),
                                 ("stay on API", 20, None, True)]:
        P.usage_points = lambda days, m=pts: ([(i * 3600.0, m / 30.0) for i in range(30)], 10)
        a = P.assess(30, pay, api)
        out.append((f"plan: {label}", "positive" if label in ("keep", "looks right") else "",
                    f"{a['recommendation']}. {a['why']} {a['action']}"))
    return out


def render_journey():
    import journey as J
    out = [(f"journey: {k}", "", f"{v[2]} `{v[3]}`") for k, v in J.STAGES.items()]
    src = open(os.path.join(HERE, "journey.py"), encoding="utf-8").read()
    import re
    for name, why, cmd in re.findall(r'blockers\.append\(\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"\)\)', src):
        out.append((f"journey: {name}", "", f"{name} ({why}) `{cmd}`"))
    return out


def render_techniques():
    import corpus
    g, _ = corpus.load_best("graph.json")
    return [(f"technique: {n['id']}", "", "For this task, one thing is worth doing: " + n["fix"])
            for n in (g or {}).get("nodes", [])]


def render_experiments():
    """The experiment offer for every technique that could be offered, and the
    three ways an experiment ends, from personal.py's real message code."""
    import corpus
    import personal as P
    g, _ = corpus.load_best("graph.json")
    proj = "-Users-x-my-repo"
    out = []
    for n in (g or {}).get("nodes", []):
        import knowledge as K
        m = K.metric_for(n, g)
        if m in P.METRIC_WORDS and n.get("effort") in P.EXP_EFFORTS \
                and "knowledge, not work" not in str(n.get("skip_when") or ""):
            out.append((f"experiment offer: {n['id']}", "", P.offer_message(proj, (1.0, n, m, 0.40))))
    a = {"title": "Keep the cache warm; don't cold-restart", "metric": "read_share",
         "before": 0.40, "after": 0.81}
    for outcome in ("kept", "dropped", "ungraded"):
        out.append((f"experiment result: {outcome}", "", P.result_message(proj, dict(a, outcome=outcome))))
    return out


def render_licence():
    """The two things a user sees when the trial ends, from entitlement.py itself."""
    import entitlement as E
    return [("trial ended (session start)", "", E.trial_ended_message())]


def render_resume():
    """The cold-resume warning, from the real hook's own message code."""
    import resume_check
    msg = resume_check.message({"source": "resume", "context_tokens": 310_000,
                                "seconds_since_last_response": 50_400,
                                "prompt_cache_likely_expired": True,
                                "estimated_cache_write_usd": 2.48})
    return [("resume: cold cache", "", msg)]


def collect():
    home = tempfile.mkdtemp(prefix="cto-voice-")
    try:
        msgs = (render_hooks(home) + render_session_start(home) + render_resume() + render_digest()
                + render_verdicts() + render_journey() + render_techniques()
                + render_experiments() + render_licence())
    finally:
        shutil.rmtree(home, ignore_errors=True)
    return msgs


def main():
    import voice_lint as L
    msgs = collect()
    args = sys.argv[1:]
    if "--list" in args:
        for label, kind, text in msgs:
            print(json.dumps({"id": label, "kind": kind, "text": text}))
        return 0
    missing = [label for label, _, text in msgs if not text]
    fails = []
    for label, kind, text in msgs:
        if text:
            shown, f = L.check(text, kind)
            if f:
                fails.append((label, f, shown))
    if "--fails" in args:
        for label, f, shown in fails:
            print(f"FAIL {label}: {'; '.join(f)}\n     reads: {shown[:200]}")
    for label in missing:
        print(f"MISSING {label}: the situation did not produce a message")
    ok = len(msgs) - len(fails) - len(missing)
    print(f"voice: {ok}/{len(msgs)} messages pass"
          + (f"; {len(fails)} fail" if fails else "")
          + (f"; {len(missing)} not rendered" if missing else ""))
    return 1 if fails or missing else 0


if __name__ == "__main__":
    sys.exit(main())
