#!/usr/bin/env python3
"""Edge cases found by the 2026-10-04 end-to-end stress test. Each check was a real bug.

Runs every entry point in a throwaway HOME, so a real install is never touched.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")


def home(history=False):
    d = tempfile.mkdtemp(prefix="cto-edge-")
    os.makedirs(os.path.join(d, ".claude", "token-coach"))
    proj = os.path.join(d, ".claude", "projects", "-p")
    os.makedirs(proj)
    if history:                          # six logged sessions: plan needs five before it judges
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        for s in range(6):
            lines = []
            for k in range(30):
                ts = (now - timedelta(days=s, minutes=60 - k)).isoformat().replace("+00:00", "Z")
                lines.append({"type": "assistant", "uuid": f"u{s}-{k}", "timestamp": ts,
                              "message": {"id": f"m{s}-{k}", "model": "claude-opus-5-5", "usage": {
                                  "input_tokens": 2000, "cache_read_input_tokens": 80000,
                                  "cache_creation_input_tokens": 1000, "output_tokens": 800}}})
            tp = os.path.join(proj, f"s{s}.jsonl")
            with open(tp, "w") as f:
                f.write("\n".join(json.dumps(l) for l in lines) + "\n")
            subprocess.run([sys.executable, os.path.join(ROOT, "session_log.py")],
                           input=json.dumps({"session_id": f"s{s}", "transcript_path": tp, "reason": "exit"}).encode(),
                           capture_output=True, env=dict(os.environ, HOME=d), timeout=60)
    return d


def run(script, args=(), stdin=b"", h=None):
    h = h or home()
    p = subprocess.run([sys.executable, os.path.join(ROOT, script)] + list(args), input=stdin,
                       capture_output=True, env=dict(os.environ, HOME=h), timeout=60)
    shutil.rmtree(h, ignore_errors=True)
    return p.returncode, p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    # plan: tiers are not prices, plan names parse, absurd prices are rejected
    _, out, _ = run("plan_advisor.py", ["--from-text", "I pay for max 20x"], h=home(True))
    check("'max 20x' is not read as $20 a month", "$20 paid" not in out and "say what you pay" in out)
    _, out, _ = run("plan_advisor.py", ["--from-text", "I'm on pro"], h=home(True))
    check("'pro' parses as the $20 plan", "$20 paid" in out)
    _, out, _ = run("plan_advisor.py", ["--from-text", "max 5x"], h=home(True))
    check("'max 5x' parses as the $100 plan", "$100 paid" in out)
    for bad in ("inf", "1e308", "nan", "-5"):
        _, out, _ = run("plan_advisor.py", ["--pay", bad], h=home(True))
        check(f"--pay {bad} is rejected, not used", "paid" not in out)

    # --json always prints JSON, even with no history
    rc, out, _ = run("cto.py", ["status", "--json"])
    try:
        ok = json.loads(out).get("status") == "no_history"
    except ValueError:
        ok = False
    check("status --json with no history prints parseable JSON", ok and rc == 0)
    rc, _, err = run("cto.py", ["--json"])
    check("a bare --json prints help instead of a traceback", rc == 2 and "Traceback" not in err)
    rc, _, err = run("cto.py", ["spend"])
    check("`cto spend` works as the help advertises", rc != 2 and "unknown command" not in err)

    # MCP: one bad frame does not kill the server
    frames = (b'[1,2]\n{"jsonrpc":"2.0","id":9,"method":"tools/list"}\n')
    _, out, err = run("mcp_server.py", stdin=frames)
    replies = [json.loads(l) for l in out.splitlines() if l.strip()]
    check("MCP answers an invalid frame with -32600 and keeps serving",
          any(r.get("error", {}).get("code") == -32600 for r in replies)
          and any(r.get("id") == 9 and "result" in r for r in replies) and "Traceback" not in err)

    # settings repairs a corrupted config instead of crashing on it
    h = home()
    with open(os.path.join(h, ".claude", "token-coach", "config.json"), "w") as f:
        f.write("[]")
    rc, _, err = run("settings.py", h=h)
    check("cto settings survives a config.json that is a list", "Traceback" not in err)

    # the status bar never shows a traceback
    for payload in (b"[1]", b"null", b'"x"', b'{"model":"opus","cost":5,"transcript_path":7}'):
        rc, out, err = run("statusline.py", stdin=payload)
        check(f"statusline survives {payload[:30]!r}", rc == 0 and "Traceback" not in err and out.strip())

    # a session id never escapes the state folder
    h = home()
    marker = os.path.join(h, "escaped.json")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "live_advisor.py")],
                       input=json.dumps({"session_id": "../../../escaped", "prompt": "carry on"}).encode(),
                       capture_output=True, env=dict(os.environ, HOME=h), timeout=60)
    check("a session id with ../ cannot write outside the state folder", not os.path.exists(marker))
    shutil.rmtree(h, ignore_errors=True)

    # transcript lines without ids are counted, not collapsed into one call
    h = home()
    proj = os.path.join(h, ".claude", "projects", "-p")
    with open(os.path.join(proj, "n.jsonl"), "w") as f:
        for k in range(5):
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-10-04T10:00:00Z", "message": {
                "model": "claude-opus-5-5", "usage": {"input_tokens": 1000, "output_tokens": 100}}}) + "\n")
    sys.path.insert(0, ROOT)
    os.environ["HOME"] = h
    import importlib
    import usage_report
    importlib.reload(usage_report)
    n = sum(1 for _ in usage_report.load_records())
    check("five id-less calls count as five", n == 5)
    shutil.rmtree(h, ignore_errors=True)

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
