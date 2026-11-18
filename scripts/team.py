#!/usr/bin/env python3
"""CTO Team: this machine's seat in a team roll-up.

Joining is opt-in, per person. Once joined, CTO sends one report a week with
NUMBERS ONLY: sessions, cost, cache read share, premium-model share, context
overrun share, how many times CTO spoke, and how many of its suggestions were
graded as working, plus the plugin version. Never prompts, code, file paths,
project or repository names, model transcripts, or anything typed. `preview`
prints the exact payload before anything is sent; `leave` deletes this seat's
numbers on the server.

  team.py join <invite-code> <name your team sees>
  team.py status
  team.py preview          the exact JSON the next report would send
  team.py send             send last week's report now (normally automatic)
  team.py leave            leave the team and delete this seat's numbers
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
SEAT = os.path.join(BASE, "team.json")
API = os.environ.get("TOKEN_COACH_TEAM_API") or "https://tokencoach.dev/api/team"
FIELDS = ("week", "sessions", "cost_usd", "read_share", "premium_share", "overrun_share",
          "nudges", "graded_wins", "plugin_version")   # mirrors the server's allowlist


def _load():
    try:
        with open(SEAT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    tmp = SEAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, SEAT)


# Cloudflare (tokencoach.dev) refuses Python's default "Python-urllib" agent with a 403.
UA = "cto-plugin (+https://tokencoach.dev)"

def _call(path, payload=None, token=None, method="POST", timeout=8):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": UA}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{API}/{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "message": f"HTTP {e.code}"}


def last_week(today=None):
    """The last complete ISO week (Monday to Sunday) before today: (label, start, end)."""
    today = today or date.today()
    start = today - timedelta(days=today.weekday() + 7)
    y, w, _ = start.isocalendar()
    return f"{y}-W{w:02d}", start, start + timedelta(days=7)


def plugin_version():
    try:
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json")) as f:
            return json.load(f).get("version")
    except (OSError, ValueError):
        return None


def build(today=None):
    """The weekly payload, from local history and the advice ledger. Numbers only."""
    import roi_ledger as R
    label, start, end = last_week(today)
    t0 = datetime.combine(start, datetime.min.time()).timestamp()
    t1 = datetime.combine(end, datetime.min.time()).timestamp()
    hist = R.load_history()
    week = [e for e in hist if t0 <= e["_ts"] < t1]
    cost = sum(float(e.get("cost") or 0) for e in week)
    prompt = sum(float(e.get("prompt") or 0) for e in week)
    read = (sum(float(e.get("read_share") or 0) * float(e.get("prompt") or 0) for e in week) / prompt) if prompt else None
    prem_cost = sum(R.premium_share(e) * float(e.get("cost") or 0) for e in week)
    premium = (prem_cost / cost) if cost else None
    overrun = (sum(R.is_overrun(e) for e in week) / len(week)) if week else None
    nudges = wins = 0
    for rec in R.load_ledger():
        ts = float(rec.get("ts") or 0)
        if t0 <= ts < t1 and rec.get("kind") != "experiment":
            nudges += 1
            try:
                g = R.grade(rec, hist)
                if g.get("status") == "graded" and g.get("material") and (g.get("moved") or 0) > 0:
                    wins += 1
            except Exception:
                pass
    r3 = lambda v: None if v is None else round(min(1.0, max(0.0, v)), 3)
    payload = {"week": label, "sessions": len(week), "cost_usd": round(cost, 2),
               "read_share": r3(read), "premium_share": r3(premium), "overrun_share": r3(overrun),
               "nudges": nudges, "graded_wins": wins}
    v = plugin_version()
    if v:
        payload["plugin_version"] = v
    assert set(payload) <= set(FIELDS)
    return payload


def send(force=False, today=None):
    seat = _load()
    if not seat.get("seat_token"):
        return "not in a team"
    payload = build(today)
    if not force and seat.get("last_week_sent") == payload["week"]:
        return "already sent"
    res = _call("report", payload, token=seat["seat_token"], timeout=4)
    if res.get("ok"):
        seat["last_week_sent"] = payload["week"]
        seat["last_sent_at"] = time.time()
        _save(seat)
        return f"sent {payload['week']}"
    if "isn't part of a team" in str(res.get("message")):
        try:
            os.remove(SEAT)
        except OSError:
            pass
        return "removed from the team by its admin; this seat's link was cleared"
    return f"not sent ({res.get('message') or 'unreachable'})"


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    seat = _load()
    if cmd == "join":
        if len(args) < 3:
            print("usage: team.py join <invite-code> <name your team sees>")
            return 1
        res = _call("join", {"invite_code": args[1], "alias": " ".join(args[2:])})
        if not res.get("ok"):
            print(f"Couldn't join: {res.get('message')}")
            return 1
        _save({"team_name": res["team_name"], "seat_id": res["seat_id"], "seat_token": res["seat_token"],
               "alias": " ".join(args[2:]), "joined_at": time.time()})
        print(f"Joined {res['team_name']} as {' '.join(args[2:])}. Each week CTO sends this "
              f"machine's numbers (no prompts, code or file names) to the team dashboard. "
              f"See exactly what: team.py preview. Leave any time: team.py leave.")
        return 0
    if cmd == "leave":
        if not seat.get("seat_token"):
            print("Not in a team.")
            return 0
        _call("leave", {}, token=seat["seat_token"])
        os.remove(SEAT)
        print(f"Left {seat.get('team_name')}. This seat's numbers were deleted from the team dashboard.")
        return 0
    if cmd == "preview":
        print(json.dumps(build(), indent=2))
        return 0
    if cmd == "send":
        print(send(force=True))
        return 0
    if not seat.get("seat_token"):
        print("Not in a team. Join with an invite code from your team's admin: "
              "/token-coach:settings team join <code> <name>.")
        return 0
    last = seat.get("last_week_sent") or "nothing yet"
    print(f"Team: {seat.get('team_name')} · you appear as {seat.get('alias')} · last report: {last}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
