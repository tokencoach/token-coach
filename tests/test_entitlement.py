#!/usr/bin/env python3
"""The trial and the Pro licence: 14 days of everything, then only the safety
pause without Pro; Dodo licence keys; never blocked by a provider outage.

Runs against a fake Dodo server on localhost; never touches the real one.

  python3 tests/test_entitlement.py      exit 1 on any failure
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CALLS = []
VALID = {"KEY-GOOD": True}


class FakeDodo(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        CALLS.append((self.path, body))
        key = body.get("license_key")
        if self.path == "/licenses/activate":
            if key not in VALID:
                return self._send(404, {})
            if not body.get("name"):
                return self._send(422, {})
            return self._send(201, {"id": "lki_1", "product": {"product_id": "p1", "name": "CTO Pro"}})
        if self.path == "/licenses/validate":
            return self._send(200, {"valid": bool(VALID.get(key))})
        if self.path == "/licenses/deactivate":
            return self._send(200, {})
        self._send(404, {})

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    srv = HTTPServer(("127.0.0.1", 0), FakeDodo)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    tmp = tempfile.mkdtemp(prefix="cto-ent-")
    try:
        import entitlement as E
        E.BASE = tmp
        E.LICENSE_PATH = os.path.join(tmp, "license.json")
        E.API = f"http://127.0.0.1:{srv.server_port}"

        def history(days_ago):
            with open(os.path.join(tmp, "history.jsonl"), "w") as f:
                ts = (datetime.now() - timedelta(days=days_ago)).isoformat()
                f.write(json.dumps({"logged_at": ts}) + "\n")

        # -- off: the build everyone has today
        E.LICENSING_ENABLED = False
        history(40)
        check("licensing off: everything allowed", E.check("advisor")[0] and E.check("task")[0])

        # -- on, inside the trial
        E.LICENSING_ENABLED = True
        history(3)
        check("day 3: in the trial, everything allowed", E.check("advisor")[0] and E.check("roi")[0])
        check("trial counts from the first logged session (11 days left)", E.trial_days_left() == 11)

        # -- on, trial over, no licence
        history(20)
        check("trial over: the safety pause stays free", E.check("safety")[0])
        check("trial over: settings and licence commands stay free",
              E.check("settings")[0] and E.check("activate")[0])
        check("trial over: coaching needs Pro", not E.check("advisor")[0] and not E.check("task")[0])
        check("hooks read the cache only and are blocked too", not E.allowed("advisor"))
        msg = E.trial_ended_message()
        check("trial-ended message names the prices and the founding offer",
              "$19/month" in msg and "$190/year" in msg and "$12/month for life" in msg)

        # -- activation against Dodo's API shape
        ok, note = E.activate("KEY-BAD")
        check("unknown key is refused with a plain reason", not ok and "not found" in note)
        CALLS.clear()
        ok, note = E.activate("KEY-GOOD")
        path, body = CALLS[-1]
        check("activation posts license_key and a hashed machine name, nothing else",
              ok and path == "/licenses/activate" and set(body) == {"license_key", "name"}
              and body["name"].startswith("cto-"))
        check("activated: coaching is back", E.check("advisor")[0] and E.allowed("advisor"))
        check("licence file is private (600)", oct(os.stat(E.LICENSE_PATH).st_mode & 0o777) == "0o600")

        # -- daily revalidation and the grace window
        lic = json.load(open(E.LICENSE_PATH))
        lic["last_check"] = time.time() - 30 * 3600
        json.dump(lic, open(E.LICENSE_PATH, "w"))
        CALLS.clear()
        ok, _ = E.validate()
        check("after 24h it revalidates with the instance id", ok and CALLS
              and CALLS[-1][1].get("license_key_instance_id") == "lki_1")

        VALID["KEY-GOOD"] = False
        lic = json.load(open(E.LICENSE_PATH)); lic["last_check"] = time.time() - 30 * 3600
        json.dump(lic, open(E.LICENSE_PATH, "w"))
        check("a cancelled licence stops coaching after revalidation", not E.validate()[0]
              and not E.check("advisor")[0] and E.check("safety")[0])

        VALID["KEY-GOOD"] = True
        lic = json.load(open(E.LICENSE_PATH)); lic["status"] = "active"; lic["last_check"] = time.time() - 3 * 86400
        json.dump(lic, open(E.LICENSE_PATH, "w"))
        E.API = "http://127.0.0.1:9"          # provider down
        check("provider down inside the grace window: keep working", E.validate()[0])
        lic["last_check"] = time.time() - 10 * 86400
        json.dump(lic, open(E.LICENSE_PATH, "w"))
        check("provider down past the grace window: coaching pauses", not E.validate()[0])
        check("a stale cache does not keep hooks unlocked forever", not E.allowed("advisor"))
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
