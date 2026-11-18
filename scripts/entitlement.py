#!/usr/bin/env python3
"""token-coach entitlement: the 14-day trial and the Pro licence (Dodo Payments).

DEFAULT: OFF. With LICENSING_ENABLED = False the plugin behaves exactly as it
always has (every feature free, zero network calls, no licence file). It goes
on only once the payment provider has approved the account and a test-mode
purchase has worked end to end on a clean machine.

The model (decided 2026-10-23, docs/pricing.md):
  * Days 1-14: everything, no card, no account.
  * After that, without Pro: only the pause before an irreversible step, plus
    the controls (settings, licence, uninstall). Taking a safety check away
    would be the wrong lesson to teach.
  * Pro: $19/month or $190/year; the first 200 customers $12/month for life.

Design decisions worth knowing:
  * Fail-open inside a grace window. If the provider is unreachable but the
    licence validated recently, the user keeps working. A billing provider's
    outage must never block someone's coding session.
  * Hooks never wait on the network: they read the cached status. The daily
    revalidation happens at session start with a short timeout.
  * Nothing personal leaves the machine: the licence key and a one-way hash of
    the machine name, no usage data.

Commands:
  activate <key>   activate a licence on this machine
  gate <feature>   print a BLOCKED message if not entitled (silent if allowed)
  status           show trial or licence state
  deactivate       release this machine's seat
"""
import hashlib
import json
import os
import socket
import sys
import time
from datetime import datetime
import urllib.error
import urllib.request

# ---------------------------------------------------------------- build flags
LICENSING_ENABLED = False          # on only after Dodo approval + a clean-machine test
DODO_LIVE = "https://live.dodopayments.com"
DODO_TEST = "https://test.dodopayments.com"
API = os.environ.get("TOKEN_COACH_LICENSE_API") or DODO_LIVE   # test mode: set to DODO_TEST
GRACE_DAYS = 7                     # offline tolerance after the last good check
RECHECK_HOURS = 24
STORE_URL = "https://tokencoach.dev/pricing"

# What keeps working after the trial without Pro. Everything else is the trial,
# then Pro. "safety" is the pause before an irreversible step (live_advisor).
ALWAYS_FREE = {"safety", "settings", "activate", "deactivate", "uninstall", "status", "statusline"}
TRIAL_DAYS = 14

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
LICENSE_PATH = os.path.join(BASE, "license.json")


def _load():
    try:
        with open(LICENSE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(LICENSE_PATH, "w") as f:
        json.dump(d, f, indent=1)
    try:
        os.chmod(LICENSE_PATH, 0o600)
    except OSError:
        pass


# Cloudflare (tokencoach.dev) refuses Python's default "Python-urllib" agent with a 403.
UA = "cto-plugin (+https://tokencoach.dev)"

def _post(path, timeout=10, **fields):
    """POST to Dodo's public licence API (no API key: keyed by the licence key)."""
    data = json.dumps({k: v for k, v in fields.items() if v}).encode()
    req = urllib.request.Request(
        f"{API}/licenses/{path}", data=data, method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode()
        return json.loads(body) if body.strip() else {}


def instance_name():
    """A stable, unreadable machine id for the provider's activation list.
    The raw hostname often carries the owner's name ("Alexs-MacBook-Pro"),
    and nothing personal leaves this machine. Hashing keeps it stable, so the
    same machine reactivates as the same seat, without saying whose it is."""
    return "cto-" + hashlib.sha256(socket.gethostname().encode()).hexdigest()[:12]


def activate(key):
    try:
        res = _post("activate", license_key=key, name=instance_name())
    except urllib.error.HTTPError as e:
        why = {403: "this licence is not active", 404: "licence key not found",
               422: "this licence is already active on its maximum number of machines; "
                    "deactivate it on another machine first"}.get(e.code, f"HTTP {e.code}")
        return False, why
    except Exception as e:
        return False, f"could not reach the licensing service ({e.__class__.__name__})"
    if not res.get("id"):
        return False, "activation refused"
    _save({"key": key, "instance_id": res["id"], "status": "active",
           "product": (res.get("product") or {}).get("name") or "CTO Pro",
           "last_check": time.time()})
    return True, (res.get("product") or {}).get("name") or "CTO Pro"


def validate(force=False, network=True, timeout=10):
    """-> (entitled: bool, note: str). Never raises. network=False reads the cache only
    (for hooks, which must never wait on the network)."""
    lic = _load()
    if not lic.get("key"):
        return False, "no licence on this machine"
    age_h = (time.time() - float(lic.get("last_check") or 0)) / 3600
    if not network or (not force and age_h < RECHECK_HOURS):
        # a cached "active" counts only while it was confirmed within the grace window
        return (lic.get("status") == "active" and age_h / 24 <= GRACE_DAYS + 1), "cached"
    try:
        res = _post("validate", timeout=timeout, license_key=lic["key"],
                    license_key_instance_id=lic.get("instance_id"))
        lic["status"] = "active" if res.get("valid") else "inactive"
        lic["last_check"] = time.time()
        _save(lic)
        return bool(res.get("valid")), lic["status"]
    except Exception:
        # provider unreachable: honour the grace window rather than block work
        if age_h / 24 <= GRACE_DAYS and lic.get("status") == "active":
            return True, f"offline, {GRACE_DAYS - int(age_h / 24)}d grace left"
        return False, "offline and grace window expired"


def first_seen():
    """Day zero is the first session ever logged, not the install timestamp: a reinstall must not restart the trial."""
    try:
        with open(os.path.join(BASE, "history.jsonl"), encoding="utf-8",
                  errors="replace") as f:
            for line in f:
                try:
                    stamp = json.loads(line).get("logged_at", "")
                except ValueError:
                    continue
                try:
                    return datetime.fromisoformat(stamp).timestamp()
                except ValueError:
                    continue
    except OSError:
        pass
    return None


def trial_days_left():
    t0 = first_seen()
    if t0 is None:
        return TRIAL_DAYS
    return max(0, TRIAL_DAYS - int((time.time() - t0) / 86400))


def earned():
    """The upgrade prompt quotes what the user actually watched us save them.

    Silent when there is nothing verified to quote: an unproven claim at the
    paywall is exactly the marketing this product is positioned against.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import roi_ledger as R
        hist, led = R.load_history(), R.load_ledger()
        total = 0.0
        for rec in led:
            g = R.grade(rec, hist)
            if g.get("status") == "graded" and g.get("material") and (g.get("moved") or 0) > 0:
                vals = [abs(v) for v in (g.get("d1"), g.get("d2")) if v is not None]
                if vals:
                    total += min(vals)      # the conservative derivation, always
        if total > 0.5:
            return f"It has verified ${total:,.2f} of savings for you so far. "
    except Exception:
        pass
    return ""


def check(feature, network=True):
    """-> (allowed, note). The trial covers everything; after it, only ALWAYS_FREE."""
    if not LICENSING_ENABLED or feature in ALWAYS_FREE:
        return True, "free"
    left = trial_days_left()
    if left > 0:
        return True, f"trial, {left}d left"
    return validate(network=network, timeout=10 if network else 4)


def allowed(feature):
    """For hooks: cached only, never the network, never raises."""
    try:
        return check(feature, network=False)[0]
    except Exception:
        return True


def trial_ended_message():
    return (f"[CTO] Your 14-day CTO trial has ended. {earned()}The pause before an "
            f"irreversible step stays on, free. Everything else needs Pro: $19/month or "
            f"$190/year, and the first 200 customers pay $12/month for life. "
            f"Do: get Pro at {STORE_URL}, then run /token-coach:settings license <key>.")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

    if cmd == "gate":
        feature = sys.argv[2] if len(sys.argv) > 2 else ""
        # Every command routes through the gate, so this is the one place that
        # sees all usage: it's how the net-ROI line knows what CTO itself cost.
        try:
            os.makedirs(BASE, mode=0o700, exist_ok=True)
            with open(os.path.join(BASE, "usage.jsonl"), "a") as f:
                f.write(json.dumps({"ts": time.time(), "feature": feature}) + "\n")
        except OSError:
            pass
        ok, note = check(feature)
        if not ok:
            print(f"BLOCKED: [CTO] /token-coach:{feature} needs CTO Pro: the 14-day trial "
                  f"has ended ({note}). {earned()}Still free: the pause before an "
                  f"irreversible step. Pro is $19/month or $190/year; the first 200 "
                  f"customers pay $12/month for life. {STORE_URL}, then "
                  f"/token-coach:settings license <key>.")
        return

    if cmd == "activate":
        if len(sys.argv) < 3:
            print("usage: activate <license-key>")
            return
        ok, note = activate(sys.argv[2].strip())
        print(f"{'Activated' if ok else 'Activation failed'}: {note}")
        return

    if cmd == "deactivate":
        lic = _load()
        if not lic.get("key"):
            print("no license stored")
            return
        try:
            _post("deactivate", license_key=lic["key"], license_key_instance_id=lic.get("instance_id"))
        except Exception:
            pass
        os.remove(LICENSE_PATH)
        print("Seat released on this machine.")
        return

    # status
    if not LICENSING_ENABLED:
        print("Licensing is OFF in this build: every feature is free.")
        return
    lic = _load()
    if not lic.get("key"):
        left = trial_days_left()
        if left > 0:
            print(f"Trial: {left} day(s) left, everything on. Pro: {STORE_URL}")
        else:
            print(f"Trial ended. Still on: the pause before irreversible steps. Pro: {STORE_URL}")
        return
    ok, note = validate(force=True)
    print(f"{'Active' if ok else 'Inactive'} · {lic.get('product') or 'CTO Pro'} "
          f"· key ...{lic['key'][-6:]} · {note}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"entitlement check unavailable ({e.__class__.__name__}): continuing")
    sys.exit(0)
