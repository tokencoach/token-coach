#!/usr/bin/env python3
"""The cache report, the status line's cache timer and the permissions readout.

Each runs against a made-up home folder, so the result never depends on this
machine's own history or settings.

  python3 tests/test_cache_permissions.py      exit 1 on any failure
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import statusline as S  # noqa: E402


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z"


def call(t, model, read, w1=0, w5=0, inp=10, rid=None):
    return {"type": "assistant", "timestamp": iso(t), "requestId": rid or f"r{t}-{read}-{w1}-{w5}",
            "message": {"model": model, "id": rid or f"m{t}-{read}-{w1}-{w5}", "usage": {
                "input_tokens": inp, "cache_read_input_tokens": read, "output_tokens": 100,
                "cache_creation_input_tokens": w1 + w5,
                "cache_creation": {"ephemeral_1h_input_tokens": w1, "ephemeral_5m_input_tokens": w5}}}}


def home_with(sessions):
    h = tempfile.mkdtemp(prefix="cto-cache-")
    proj = os.path.join(h, ".claude", "projects", "-demo")
    os.makedirs(proj)
    for name, rows in sessions.items():
        with open(os.path.join(proj, name + ".jsonl"), "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    return h


def run(script, home, args=(), cwd=None):
    e = dict(os.environ, HOME=home)
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], env=e,
                       capture_output=True, text=True, cwd=cwd or home)
    return p.returncode, p.stdout, p.stderr


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    now = time.time()
    big = 200_000
    # ---- cache report: one of each cause
    h = home_with({
        "idle": [call(now - 9000, "claude-sonnet-5", big, w1=500),
                 call(now - 9000 + 5400, "claude-sonnet-5", 0, w1=big)],          # 90 min gap, 1h cache
        "switch": [call(now - 4000, "claude-sonnet-5", big, w1=500),
                   call(now - 3990, "claude-opus-5-5", 0, w1=big)],               # model changed
        "other": [call(now - 3000, "claude-sonnet-5", big, w1=500),
                  call(now - 2990, "claude-sonnet-5", 0, w1=big)],                # no gap, same model
        "compact": [call(now - 2000, "claude-sonnet-5", big, w1=500),
                    {"type": "system", "subtype": "compact_boundary", "timestamp": iso(now - 1995)},
                    call(now - 1990, "claude-sonnet-5", 0, w1=30_000)],           # expected rebuild
        "healthy": [call(now - 900, "claude-sonnet-5", big, w1=500),
                    call(now - 890, "claude-sonnet-5", big + 500, w1=600)],
    })
    rc, out, err = run("cache_report.py", h, ["--json"])
    r = json.loads(out) if rc == 0 and out.strip() else {}
    c = r.get("causes") or {}
    check("the cache report runs and returns JSON", rc == 0 and c)
    check("a reply after a 90-minute gap on a one-hour cache is an idle loss", c.get("idle", {}).get("n") == 1)
    check("a reply on a different model is a model-switch loss", c.get("model", {}).get("n") == 1)
    check("a loss with no gap and no switch is 'other'", c.get("other", {}).get("n") == 1)
    check("a rebuild right after /compact is expected, not a loss",
          r.get("expected_rebuilds", {}).get("n") == 1 and sum(x["n"] for x in c.values()) == 3)
    check("it reads the one-hour lifetime from the cache writes", r.get("ttl") == "1h")
    check("every loss carries a cost above zero", all(c[k]["usd"] > 0 for k in c))
    check("the advice names a cause and a fix", r.get("headline") and r.get("fix"))
    rc, out, err = run("cache_report.py", h)
    check("the readable report names THE FIX and has no traceback",
          rc == 0 and "THE FIX" in out and "Traceback" not in err)
    check("no em dash in the report", "—" not in out)

    # five-minute cache, breaks under an hour: the advice is the longer lifetime
    h5 = home_with({f"s{i}": [call(now - 8000 - i * 100, "claude-sonnet-5", big, w5=500),
                             call(now - 8000 - i * 100 + 900, "claude-sonnet-5", 0, w5=big)]
                    for i in range(3)})
    r5 = json.loads(run("cache_report.py", h5, ["--json"])[1])
    check("a five-minute cache with 15-minute breaks is told about promptCacheTtl",
          r5["ttl"] == "5m" and "promptCacheTtl" in r5["fix"])

    # nothing to report
    he = home_with({})
    rc, out, err = run("cache_report.py", he)
    check("an empty history says so and does not crash", rc == 0 and "No Claude Code sessions" in out)
    hh = home_with({"ok": [call(now - 900, "claude-sonnet-5", big, w1=500),
                           call(now - 890, "claude-sonnet-5", big + 500, w1=600)]})
    check("a healthy cache is called healthy, with nothing to change",
          "Nothing to change" in json.loads(run("cache_report.py", hh, ["--json"])[1])["fix"])

    # ---- status line cache timer
    t = 1_000_000
    warm = {"caching_observed": True, "warm": True, "ttl": "1h", "expires_at": t + 2520,
            "recache_tokens_if_cold": 310_000}
    check("a warm cache shows the minutes left", "warm" in S.cache_timer(warm, t) and "42m" in S.cache_timer(warm, t))
    soon = dict(warm, expires_at=t + 240)
    check("the last fifth shows what going cold would re-read",
          "4m left" in S.cache_timer(soon, t) and "310k to re-read" in S.cache_timer(soon, t))
    cold = dict(warm, warm=False, expires_at=None)
    check("a cold cache says cold and the size", "cold" in S.cache_timer(cold, t) and "310k" in S.cache_timer(cold, t))
    check("no prompt_cache object keeps the old segment", S.cache_timer(None, t) == "" and S.cache_timer({}, t) == "")
    check("a five-minute cache warns inside its last minute",
          "left" in S.cache_timer({"caching_observed": True, "warm": True, "ttl": "5m", "expires_at": t + 45}, t))
    payload = json.dumps({"model": {"display_name": "Demo"}, "prompt_cache": "nonsense"})
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "statusline.py")], input=payload,
                       capture_output=True, text=True, env=dict(os.environ, HOME=he))
    check("the status line survives a malformed prompt_cache", p.returncode == 0 and p.stdout.strip() and "Traceback" not in p.stderr)

    # ---- permissions readout
    def project(settings, local=None, files=()):
        hp = tempfile.mkdtemp(prefix="cto-perm-")
        proj = os.path.join(hp, "proj")
        os.makedirs(os.path.join(proj, ".claude"))
        os.makedirs(os.path.join(hp, ".claude"))
        if settings is not None:
            json.dump(settings, open(os.path.join(proj, ".claude", "settings.json"), "w"))
        if local is not None:
            json.dump(local, open(os.path.join(proj, ".claude", "settings.local.json"), "w"))
        for f in files:
            open(os.path.join(proj, f), "w").write("x")
        return hp, proj

    def perms(settings, local=None, files=()):
        hp, proj = project(settings, local, files)
        rc, out, err = run("permissions.py", hp, ["--json"], cwd=proj)
        return json.loads(out) if rc == 0 else {}, hp, proj

    d, hp, proj = perms({"permissions": {"defaultMode": "bypassPermissions", "allow": ["Bash"]}})
    lv = [f["level"] for f in d.get("findings", [])]
    check("bypass mode as the default is flagged first", d.get("mode") == "bypassPermissions" and lv[:1] == ["!!"])
    check("a bare Bash allow rule is flagged", any("Any shell command" in f["what"] for f in d["findings"]))
    d, _, _ = perms({"permissions": {"allow": ["Bash(python3 *)", "Bash(git push *)", "Bash(npm test)"]}})
    what = " ".join(f["what"] for f in d["findings"])
    check("a wildcard on an interpreter is named", "Bash(python3 *)" in what)
    check("a wildcard on git push is named as hard to undo", "Bash(git push *)" in what)
    check("an exact, harmless command is not flagged", "npm test" not in what)
    d, _, _ = perms({"permissions": {"allow": ["Bash(rm -v /tmp/one-file.txt)"]}})
    check("an exact command without a wildcard is not flagged", not d["findings"])
    d, _, _ = perms({"permissions": {}}, files=[".env"])
    check("a readable .env with no deny rule is flagged, with the rule to add",
          any("Read(./.env)" in f["fix"] for f in d["findings"]))
    d, _, _ = perms({"permissions": {"deny": ["Read(./.env)"]}}, files=[".env"])
    check("a deny rule for .env clears that finding", not any(".env" in f["what"] for f in d["findings"]))
    d, _, _ = perms({"permissions": {"allow": ["Bash(ls *)"]}}, local={"permissions": {"deny": ["WebFetch"], "ask": ["Bash(git push *)"]}})
    r = d["rules"]
    check("rules are merged from project and local files",
          len(r["allow"]) == 1 and len(r["deny"]) == 1 and len(r["ask"]) == 1 and len(d["files"]) == 2)
    d, hp, proj = perms(None)
    check("no settings files: defaults, no findings, no crash", d.get("mode") == "default" and d["findings"] == [])
    hp, proj = project({"permissions": {"allow": ["Bash"]}})
    before = open(os.path.join(proj, ".claude", "settings.json")).read()
    rc, out, err = run("permissions.py", hp, cwd=proj)
    check("the readable readout names THE FIX and says it only reads",
          rc == 0 and "THE FIX" in out and "only reads" in out and "Traceback" not in err)
    check("it never changes a settings file", open(os.path.join(proj, ".claude", "settings.json")).read() == before)
    check("no em dash in the readout", "—" not in out)
    open(os.path.join(proj, ".claude", "settings.json"), "w").write("{not json")
    rc, out, err = run("permissions.py", hp, cwd=proj)
    check("a broken settings file is skipped, not fatal", rc == 0 and "Traceback" not in err)

    # ---- resume check: the warning before the first message of a cold resume
    def resume(payload, home=None, env_extra=None):
        e = dict(os.environ, HOME=home or tempfile.mkdtemp(prefix="cto-resume-"))
        e.pop("TOKEN_COACH_QUIET", None)
        e.update(env_extra or {})
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "resume_check.py")],
                           input=json.dumps(payload) if not isinstance(payload, str) else payload,
                           capture_output=True, text=True, env=e)
        return p.returncode, p.stdout.strip(), p.stderr
    cold_resume = {"source": "resume", "context_tokens": 310_000, "seconds_since_last_response": 50_400,
                   "prompt_cache_likely_expired": True, "estimated_cache_write_usd": 2.48}
    rc, out, err = resume(cold_resume)
    msg = json.loads(out).get("systemMessage", "") if out else ""
    check("a big session resumed on a cold cache warns the user, not Claude",
          rc == 0 and msg.startswith("CTO:") and "310k" in msg and "14 hours ago" in msg and "additionalContext" not in out)
    check("the warning gives both choices", "carry on" in msg and "/clear" in msg)
    check("the warning is under 60 words and has no em dash", len(msg.split()) <= 60 and "\u2014" not in msg)
    check("a warm resume says nothing", resume(dict(cold_resume, prompt_cache_likely_expired=False))[1] == "")
    check("a small session says nothing", resume(dict(cold_resume, context_tokens=40_000))[1] == "")
    check("a fresh start says nothing", resume(dict(cold_resume, source="startup"))[1] == "")
    check("older Claude Code without the fields says nothing", resume({"source": "resume"})[1] == "")
    check("level off says nothing", resume(cold_resume, env_extra={"TOKEN_COACH_QUIET": "1"})[1] == "")
    rc, out, err = resume("not json")
    check("garbage input is survived silently", rc == 0 and out == "" and "Traceback" not in err)
    hooks = json.load(open(os.path.join(HERE, "..", "hooks", "hooks.json")))["hooks"]["SessionStart"]
    check("the resume hook is registered on resume only",
          any(h.get("matcher") == "resume" and "resume_check.py" in h["hooks"][0]["command"] for h in hooks))

    # ---- job plan: a repeated request shape, priced every sound way
    import job_plan as J
    p = J.plan(20000, 1800, 350, 40, wait=True, now="claude-opus-5-5")
    by = {r["model"]: r for r in p["rows"]}
    check("the plan ranks cheapest first", [r["pick"]["usd"] for r in p["rows"]] == sorted(r["pick"]["usd"] for r in p["rows"]))
    check("caching the shared part beats sending it in full", by["claude-opus-5-5"]["pick"]["usd"] < p["now"]["usd"])
    plain = [o for o in J.options("claude-opus-5-5", 20000, 1800, 350, 40, True) if o["mode"] == "one at a time"][0]["usd"]
    batch = [o for o in J.options("claude-opus-5-5", 20000, 1800, 350, 40, True) if o["mode"] == "batch"][0]["usd"]
    check("a batch is exactly half the plain price", abs(batch - plain / 2) < 1e-9 and abs(plain - p["now"]["usd"]) < 1e-9)
    check("a batch that also hits the cache is offered as best case, never as the sure pick",
          by["claude-opus-5-5"]["best_case"] and not by["claude-opus-5-5"]["pick"].get("best_case"))
    check("no batch options when results cannot wait",
          all("batch" not in o["mode"] for o in J.options("claude-sonnet-5", 100, 2000, 100, 10, False)))
    check("a shared part under 1,024 tokens is not priced as cached",
          all("cached" not in o["mode"] for o in J.options("claude-sonnet-5", 100, 500, 100, 10, True)))
    check("one request has nothing to cache", not J.plan(1, 5000, 100, 50)["cacheable"])
    txt = J.render(p)
    check("the plan always ends with the quality check before a cheaper model",
          "already labelled" in txt and "only saves money if it passes" in txt)
    check("the plan text has no em dash", "\u2014" not in txt)
    hand = (1800 * 4.0 * 1.25 + 19999 * 1800 * 4.0 * 0.1 + 20000 * (350 * 4.0 + 40 * 20.0)) / 1e6
    import usage_report as UR
    i, o, _ = UR.price_at("claude-opus-5-5", 2150)
    hand = (1800 * i * UR.CACHE_5M_X + 19999 * 1800 * i * UR.cache_read_x("claude-opus-5-5") + 20000 * (350 * i + 40 * o)) / 1e6
    check("the cached price matches the arithmetic by hand", abs(by["claude-opus-5-5"]["pick"]["usd"] - hand) < 1e-9)
    rc, out, err = run("job_plan.py", he, [])
    check("no arguments prints usage, not a traceback", rc == 2 and "--items" in out and "Traceback" not in err)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
