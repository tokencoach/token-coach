#!/usr/bin/env python3
"""Outcome sharing: off by default, sends only after opt-in, carries no content,
deletes on the way out. Runs against a local fake server, from a fixture home.

  python3 tests/test_outcomes.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
SCRIPT = os.path.join(ROOT, "scripts", "outcomes.py")

SECRET = "billing-refactor-acme-SECRET"    # must never appear in anything that leaves


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    received = []

    class H(BaseHTTPRequestHandler):
        def _take(self):
            n = int(self.headers.get("content-length") or 0)
            received.append((self.command, self.rfile.read(n).decode(), self.headers.get("user-agent")))
            self.send_response(204)
            self.end_headers()

        do_POST = do_DELETE = _take

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/api/o"

    home = tempfile.mkdtemp(prefix="cto-outcomes-")
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(base)
    now = time.time()
    rows = [
        {"id": "r1", "ts": now - 86400, "kind": "context", "metric": "overrun_share", "message": f"tip about {SECRET}",
         "session_id": "s1", "arm": "fired", "key": "ctx85", "node": None, "project": SECRET},
        {"id": "r2", "ts": now - 86400, "kind": "context", "metric": "overrun_share", "message": "x",
         "session_id": "s2", "arm": "held", "key": "ctx70", "node": None},
        {"id": "r3", "ts": now - 86400, "kind": "technique", "metric": "none", "message": "x",
         "session_id": "s3", "arm": "fired", "key": "tech:mine", "node": f"{SECRET}-my-local-node"},
        {"id": "r4", "ts": now - 86400, "kind": "technique", "metric": "none", "message": "x",
         "session_id": "s4", "arm": "fired", "key": "tech:cache-warmth", "node": "cache-warmth"},
    ]
    with open(os.path.join(base, "ledger.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(base, "adoption.jsonl"), "w") as f:
        f.write(json.dumps({"id": "r1", "arm": "fired", "adopted": True, "decided_at": now}) + "\n")
        f.write(json.dumps({"id": "r2", "arm": "held", "adopted": False, "decided_at": now}) + "\n")
    with open(os.path.join(base, "history.jsonl"), "w") as f:
        f.write(json.dumps({"session_id": "s1", "logged_at": "2026-10-30T10:00:00", "cost": 1.0,
                            "project": SECRET, "cwd": f"/Users/x/{SECRET}"}) + "\n")

    env = dict(os.environ, HOME=home, TOKEN_COACH_OUTCOMES_URL=url)
    env.pop("TOKEN_COACH_OFFLINE", None)

    def run(*a, **kw):
        return subprocess.run([sys.executable, SCRIPT, *a], env={**env, **kw}, capture_output=True, text=True)

    # the default
    out = run()
    check("showing the report works", out.returncode == 0 and "the exact payload" in out.stdout)
    check("showing it sends nothing", not received)
    check("it says sharing is off", "off (the default)" in out.stdout)
    r = run("send")
    check("sharing is off by default: send does nothing", "off" in r.stdout and not received)

    payload = json.loads(run("--json").stdout)
    text = json.dumps(payload)
    check("no project name, path or message text in the payload", SECRET not in text)
    arms = {(a["id"], a["arm"]): a for a in payload["arms"]}
    check("a technique the user taught locally leaves only as 'local'", ("local", "fired") in arms)
    check("a shipped technique keeps its id", ("cache-warmth", "fired") in arms)
    check("a tip with no node uses its fixed name", ("ctx85", "fired") in arms and ("ctx70", "held") in arms)
    check("both arms are counted", arms[("ctx85", "fired")]["adopted"] == 1 and arms[("ctx70", "held")]["decided"] == 1)
    check("the report says whether the holdout is on", payload["holdout"] is True)

    if shutil.which("node"):
        code = ('import {validate} from ' + json.dumps("file://" + os.path.join(ROOT, "ops/pages/functions/api/o.js").replace(" ", "%20"))
                + '; let s=""; process.stdin.on("data",d=>s+=d); process.stdin.on("end",()=>process.exit(validate(JSON.parse(s))?0:1));')
        v = subprocess.run(["node", "--input-type=module", "-e", code], input=text, text=True, capture_output=True)
        check("the server accepts exactly what the client builds", v.returncode == 0)

    # opting in
    on = run("on")
    check("turning it on shows the payload first", "the exact payload" in on.stdout and "on, weekly" in on.stdout)
    check("turning it on does not itself send", not received)
    r = run("send")
    check("after opt-in, send posts it once", "sent" in r.stdout and len(received) == 1 and received[0][0] == "POST")
    check("what was posted carries no content", SECRET not in received[0][1])
    check("it uses an agent Cloudflare accepts", "cto-plugin" in (received[0][2] or ""))
    check("the user can read what went", os.path.exists(os.path.join(base, "outcomes-last-sent.json")))
    r = run("send")
    check("at most once a week", "already" in r.stdout and len(received) == 1)
    r = run("send", TOKEN_COACH_OFFLINE="1")
    check("offline mode beats opt-in", "off" in r.stdout and len(received) == 1)

    # a dead server never hurts anything
    r = run("send", "--force", TOKEN_COACH_OUTCOMES_URL="http://127.0.0.1:9/api/o")
    check("a failed send reports failed and exits clean", "failed" in r.stdout and r.returncode == 0)

    # opting out
    r = run("off")
    check("turning it off deletes what was sent",
          received[-1][0] == "DELETE" and "deleted" in r.stdout and json.loads(received[-1][1]).keys() == {"install_id"})
    n = len(received)
    r = run("send")
    check("and nothing is sent after that", "off" in r.stdout and len(received) == n)
    check("local copies of what was sent are gone", not os.path.exists(os.path.join(base, "outcomes-last-sent.json")))

    srv.shutdown()
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
