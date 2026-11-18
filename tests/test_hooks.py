#!/usr/bin/env python3
"""Behaviour tests for the in-session hook: when it speaks, when it stays
silent, and what it offers to do. Runs the real hook in a throwaway home.

  python3 tests/test_hooks.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "live_advisor.py")
RISKY = "drop the users table in prod tonight, paying customers are live"


class Home:
    def __init__(self, level=None):
        self.dir = tempfile.mkdtemp(prefix="cto-test-")
        self.base = os.path.join(self.dir, ".claude", "token-coach")
        os.makedirs(self.base)
        if level:
            with open(os.path.join(self.base, "config.json"), "w") as f:
                json.dump({"level": level}, f)
        # behaviour tests check what a shown tip says; the holdout has its own tests
        self.env = dict(os.environ, HOME=self.dir, TOKEN_COACH_NO_HOLDOUT="1")
        self.env.pop("TOKEN_COACH_QUIET", None)

    def transcript(self, sid, model, cache_read, cache_write=1000):
        p = os.path.join(self.dir, f"{sid}.jsonl")
        with open(p, "w") as f:
            f.write(json.dumps({"type": "assistant", "message": {"model": model, "usage": {
                "input_tokens": 1000, "cache_read_input_tokens": cache_read,
                "cache_creation_input_tokens": cache_write, "output_tokens": 500}}}) + "\n")
        return p

    def say(self, sid, prompt, tp=None):
        d = {"session_id": sid, "prompt": prompt, "cwd": self.dir}
        if tp:
            d["transcript_path"] = tp
        o = subprocess.run([sys.executable, HOOK], input=json.dumps(d), capture_output=True,
                           text=True, env=self.env).stdout.strip()
        return json.loads(o)["hookSpecificOutput"]["additionalContext"] if o else ""

    def ledger(self):
        p = os.path.join(self.base, "ledger.jsonl")
        return [json.loads(l) for l in open(p)] if os.path.exists(p) else []

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    h = Home()
    first = h.say("a", RISKY)
    check("pauses before an irreversible step on the first prompt", "ASK BEFORE PROCEEDING" in first)
    check("pauses only once per session", "ASK BEFORE PROCEEDING" not in h.say("a", RISKY))
    check("stays silent on a small, safe task", h.say("b", "rename the variables in utils.py to snake_case please") == "")
    t85 = h.say("c", "carry on with the refactor", h.transcript("c", "claude-haiku-4-5", 170000))
    check("at 85% offers to write the handoff and act on yes",
          "offer to write the handoff note" in t85 and "If they say yes" in t85)
    check("names /clear as the user's to run", "`/clear` is theirs to run" in t85)
    t50 = h.say("d", "carry on with the refactor", h.transcript("d", "claude-haiku-4-5", 101000))
    check("at 50% offers the scout subagent", "scout subagent" in t50 and "If they say yes" in t50)
    tech = h.say("e", "how should I structure my prompt caching so repeated context is cheaper across a long refactor session")
    check("a technique comes with an offer to do it", "offer to do it" in tech)
    big = h.say("f", "carry on with the refactor", h.transcript("f", "claude-unlisted-9", 600000))
    check("a context past 200k reads against a 1M window, even for an unlisted model",
          "(60%)" in big and "301%" not in big)

    # right-sizing: a repeated shape the scan saw on a premium tier
    task = "write the ipoagent nightly scheduled task summary for today"
    sig = json.loads(subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(HOOK), "knowledge.py"), "resolve", task,
         "--json"], capture_output=True, text=True, env=h.env).stdout)["signature"]
    with open(os.path.join(h.base, "premium_shapes.json"), "w") as f:
        json.dump({"ts": 0, "shapes": [{"signature": sig, "count": 4, "sessions": 4,
                                        "model": "claude-opus-5-5"}]}, f)
    small = h.say("g", task, h.transcript("g", "claude-opus-5-5", 20000))
    check("a repeated premium task, small context: switch in place with /model",
          "`/model claude-sonnet-5`" in small and "theirs to run" in small)
    large = h.say("h", task, h.transcript("h", "claude-opus-5-5", 120000))
    check("a repeated premium task, large context: hand off, then /clear and /model",
          "token-coach:handoff" in large and "`/clear`" in large
          and "`/model claude-sonnet-5`" in large and "If they say yes" in large)
    cheap = h.say("i", task, h.transcript("i", "claude-sonnet-5", 20000))
    check("stays quiet on the right-sizing when already on the workhorse",
          "premium model" not in cheap)
    check("the right-sizing nudge is graded on premium_share",
          any(e.get("metric") == "premium_share" for e in h.ledger()))
    sys.path.insert(0, os.path.join(os.path.dirname(HOOK)))
    from usage_report import window_for
    check("a logged session past 200k is stored against a 1M window",
          window_for("claude-unlisted-9", 777980) == 1_000_000 and window_for("claude-unlisted-9", 50000) == 200_000)
    recs = [r for r in h.ledger() if r.get("kind") == "technique"]
    check("technique advice is logged with its technique and metric", recs and recs[0].get("node") and recs[0].get("metric"))
    h.close()

    q = Home("quiet")
    check("quiet still pauses before an irreversible step", "ASK BEFORE PROCEEDING" in q.say("a", RISKY))
    q85 = q.say("c", "carry on", q.transcript("c", "claude-haiku-4-5", 170000))
    check("quiet gives the 85% advice but never offers to act", q85 and "If they say yes" not in q85)
    check("quiet skips technique suggestions", q.say("e", "how should I structure my prompt caching so repeated context is cheaper across a long refactor session") == "")
    q.close()

    o = Home("off")
    check("off is silent, even before an irreversible step", o.say("a", RISKY) == "")
    o.close()

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
