#!/usr/bin/env python3
"""Units tests: a subscriber never sees an API-equivalent dollar figure as a
cost on the always-on surfaces; someone paying per token still does.

  python3 tests/test_units.py      exit 1 on any failure
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")


def home(account=None, plan=None, sessions=0):
    d = tempfile.mkdtemp(prefix="cto-units-")
    base = os.path.join(d, ".claude", "token-coach")
    os.makedirs(base)
    if account:
        with open(os.path.join(d, ".claude.json"), "w") as f:
            json.dump({"oauthAccount": account}, f)
    if plan:
        with open(os.path.join(base, "config.json"), "w") as f:
            json.dump({"plan": plan}, f)
    with open(os.path.join(base, "history.jsonl"), "w") as f:
        for i in range(sessions):
            f.write(json.dumps({"cost": 10.0, "logged_at": f"2026-10-{10 + i:02d}T10:00:00"}) + "\n")
    return d


def env_for(h, **extra):
    e = {k: v for k, v in os.environ.items()
         if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "TOKEN_COACH_QUIET")}
    e.update(HOME=h, **extra)
    return e


def mode(h, **extra):
    out = subprocess.run([sys.executable, "-c", "import units, json; print(json.dumps(units.billing()))"],
                         cwd=SCRIPTS, env=env_for(h, **extra), capture_output=True, text=True).stdout
    return json.loads(out)


def statusline(h, cost, **extra):
    data = {"model": {"id": "claude-sonnet-5", "display_name": "Sonnet 5"},
            "cost": {"total_cost_usd": cost}}
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "statusline.py")],
                          input=json.dumps(data), env=env_for(h, **extra),
                          capture_output=True, text=True).stdout


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    pro = {"organizationType": "claude_pro", "billingType": "apple_subscription"}

    # U1 detection
    check("U1: nothing known reads unknown, never api", mode(home())["mode"] == "unknown")
    m = mode(home(account=pro))
    check("U1: a Pro account is detected as a $20 subscription",
          m["mode"] == "subscription" and m["plan"] == "Pro" and m["price"] == 20.0)
    m = mode(home(account={"organizationType": "claude_max",
                           "organizationRateLimitTier": "default_claude_max_20x"}))
    check("U1: Max 20x is detected, with no guessed price",
          m["plan"] == "Max 20x" and m["price"] is None)
    check("U1: a desktop-app base URL alone is not API billing",
          mode(home(account=pro), ANTHROPIC_BASE_URL="http://localhost:1234")["mode"] == "subscription"
          and mode(home(), ANTHROPIC_BASE_URL="http://localhost:1234")["mode"] == "unknown")
    check("U1: an OpenRouter base URL is API billing",
          mode(home(), ANTHROPIC_BASE_URL="https://openrouter.ai/api")["mode"] == "api")
    check("U1: an explicit plan beats detection",
          mode(home(account=pro, plan={"mode": "api"}))["mode"] == "api")
    check("U1: an API key beats a Pro login (Claude Code bills the key)",
          mode(home(account=pro), ANTHROPIC_API_KEY="sk-test")["mode"] == "api")
    check("U1: Bedrock, Vertex and a gateway token are per-token billing",
          all(mode(home(account=pro), **{k: "1"})["mode"] == "api"
              for k in ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                        "ANTHROPIC_AUTH_TOKEN")))
    check("U1: a Bedrock switch set to 0 is off",
          mode(home(account=pro), CLAUDE_CODE_USE_BEDROCK="0")["mode"] == "subscription")
    note = subprocess.run([sys.executable, "-c", "import units; print(units.report_note())"],
                          cwd=SCRIPTS, env=env_for(home(account=dict(pro, hasExtraUsageEnabled=True))),
                          capture_output=True, text=True).stdout
    check("U1: extra usage is named as billed per token past the limits",
          "Extra usage is on" in note and "Pro plan" in note)

    # U2 the always-on statusline
    sub = statusline(home(account=pro, sessions=6), 15.0)
    check("U2: a subscriber's statusline shows no dollars", "$" not in sub)
    check("U2: it shows the session against their usual one", "1.5x your usual" in sub)
    check("U2: someone paying per token still sees dollars",
          "$15.00" in statusline(home(plan={"mode": "api"}, sessions=6), 15.0))
    check("U2: no baseline yet, no figure (rather than a bare dollar)",
          "$" not in statusline(home(account=pro), 15.0))

    # U3 the in-session caching note, which fires every 10th prompt
    def caching_note(h):
        tp = os.path.join(h, "s.jsonl")
        with open(tp, "w") as f:
            f.write(json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5", "usage": {
                "input_tokens": 1000, "cache_read_input_tokens": 400_000,
                "cache_creation_input_tokens": 1000, "output_tokens": 500}}}) + "\n")
        out = ""
        for _ in range(10):
            o = subprocess.run([sys.executable, os.path.join(SCRIPTS, "live_advisor.py")],
                               input=json.dumps({"session_id": "s", "prompt": "carry on",
                                                 "cwd": h, "transcript_path": tp}),
                               env=env_for(h), capture_output=True, text=True).stdout.strip()
            if o:
                out = json.loads(o)["hookSpecificOutput"]["additionalContext"]
        return out

    note = caching_note(home(account=pro))
    check("U3: the caching note fires for a subscriber", "cache is doing its job" in note)
    check("U3: and carries no dollar figure", note and "$" not in note)
    check("U3: someone paying per token still gets the dollar saving",
          "$" in caching_note(home(plan={"mode": "api"})))
    lint = subprocess.run([sys.executable, os.path.join(SCRIPTS, "voice_lint.py"), "--text", note],
                          capture_output=True, text=True)
    check("U3: the subscriber wording passes the voice lint", lint.returncode == 0)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
