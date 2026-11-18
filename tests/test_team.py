#!/usr/bin/env python3
"""CTO Team, plugin side: the weekly report is numbers only, sent once a week,
and leaving really leaves. Runs against a fake team server on localhost.

  python3 tests/test_team.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SERVER_FIELDS = {"week", "sessions", "cost_usd", "read_share", "premium_share", "overrun_share",
                 "nudges", "graded_wins", "plugin_version"}   # the server's allowlist
GOT = []
AGENTS = []
STATE = {"removed": False}


class FakeTeam(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        body = json.loads(raw or b"{}")
        GOT.append((self.path, body, self.headers.get("authorization")))
        AGENTS.append(self.headers.get("user-agent") or "")
        if self.path.endswith("/join"):
            if body.get("invite_code") != "a" * 24:
                return self._send(404, {"ok": False, "message": "That invite code isn't valid."})
            return self._send(200, {"ok": True, "seat_id": "s_1", "seat_token": "f" * 64, "team_name": "Platform"})
        if self.path.endswith("/report"):
            if STATE["removed"]:
                return self._send(401, {"ok": False, "message": "This seat isn't part of a team any more."})
            bad = set(body) - SERVER_FIELDS
            return self._send(400 if bad else 200, {"ok": not bad})
        if self.path.endswith("/leave"):
            return self._send(200, {"ok": True})
        self._send(404, {"ok": False})

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def write_history(home):
    base = os.path.join(home, ".claude", "token-coach")
    os.makedirs(base, exist_ok=True)
    monday = date.today() - timedelta(days=date.today().weekday() + 7)
    with open(os.path.join(base, "history.jsonl"), "w") as f:
        for i in range(3):
            ts = datetime.combine(monday + timedelta(days=i), datetime.min.time()) + timedelta(hours=10)
            f.write(json.dumps({"session_id": f"s{i}", "logged_at": ts.isoformat(),
                                "project": "-Users-alex-secret-client-repo", "cost": 10.0 + i,
                                "prompt": 100_000, "read_share": 0.8,
                                "models": {"claude-opus-5": 6.0, "claude-sonnet-5": 4.0 + i},
                                "end_context": 190_000 if i == 0 else 50_000, "window": 200_000}) + "\n")


def run(home, api, *args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "team.py"), *args],
                          capture_output=True, text=True, timeout=60,
                          env=dict(os.environ, HOME=home, TOKEN_COACH_TEAM_API=api))


CHILD_SEND = r'''
import sys; sys.path.insert(0, ROOT + "/scripts")
import team
print(team.send())
'''


def send(home, api):
    r = subprocess.run([sys.executable, "-c", f"ROOT={ROOT!r}\n" + CHILD_SEND], capture_output=True, text=True,
                       timeout=60, env=dict(os.environ, HOME=home, TOKEN_COACH_TEAM_API=api))
    return (r.stdout.strip().splitlines() or [""])[-1] + r.stderr[-300:]


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    srv = HTTPServer(("127.0.0.1", 0), FakeTeam)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = f"http://127.0.0.1:{srv.server_port}/api/team"
    home = tempfile.mkdtemp(prefix="cto-team-")
    try:
        write_history(home)
        seat_file = os.path.join(home, ".claude", "token-coach", "team.json")

        out = run(home, api, "preview")
        payload = json.loads(out.stdout)
        check("preview: only the server's allowed fields", set(payload) <= SERVER_FIELDS)
        check("preview: no project name, path or user name anywhere", "secret" not in out.stdout
              and "alex" not in out.stdout and "Users" not in out.stdout)
        check("preview: last week's numbers (3 sessions, $33.00)", payload["sessions"] == 3 and payload["cost_usd"] == 33.0)
        check("preview: one in three sessions overran", abs(payload["overrun_share"] - 0.333) < 0.002)

        check("not in a team: nothing is sent", send(home, api).startswith("not in a team") and not GOT)
        bad = run(home, api, "join", "b" * 24, "Alex")
        check("a wrong invite code is refused plainly", bad.returncode == 1 and "isn't valid" in bad.stdout)
        ok = run(home, api, "join", "a" * 24, "Rocket", "Racoon")
        check("join works and says what will be sent", ok.returncode == 0 and "no prompts, code or file names" in ok.stdout)
        check("the seat file is private (600)", oct(os.stat(seat_file).st_mode & 0o777) == "0o600")
        check("the join sends only the invite code and the chosen name",
              set(GOT[-1][1]) == {"invite_code", "alias"} and GOT[-1][1]["alias"] == "Rocket Racoon")

        GOT.clear()
        first = send(home, api)
        check("first session start of the week sends the report", first.startswith("sent ") and len(GOT) == 1)
        check("the report authenticates with the seat token", GOT[-1][2] == "Bearer " + "f" * 64)
        check("every request names CTO, never Python's default agent (Cloudflare 403s it)", AGENTS and all(u.startswith("cto-plugin") for u in AGENTS))
        check("the sent report has only allowed fields", set(GOT[-1][1]) <= SERVER_FIELDS)
        check("the next session start that week sends nothing", send(home, api) == "already sent" and len(GOT) == 1)

        STATE["removed"] = True
        json_seat = json.load(open(seat_file)); json_seat.pop("last_week_sent", None)
        json.dump(json_seat, open(seat_file, "w"))
        msg = send(home, api)
        check("removed by the admin: the local link is cleared", "removed" in msg and not os.path.exists(seat_file))

        STATE["removed"] = False
        run(home, api, "join", "a" * 24, "Rocket")
        left = run(home, api, "leave")
        check("leave tells the server and forgets the seat", "deleted" in left.stdout
              and GOT[-1][0].endswith("/leave") and not os.path.exists(seat_file))
    finally:
        srv.shutdown()
        shutil.rmtree(home, ignore_errors=True)

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
