#!/usr/bin/env python3
"""CTO settings: every control in one place, and what each one means.

  settings.py [show] [--json]      the current state of every control
  settings.py level on|quiet|off   how much CTO speaks up
  settings.py sync on|off|now      daily technique and price updates
  settings.py share [on|off]        the exact outcome report; on sends it weekly, off stops and deletes
  settings.py team [join <code> <name> | status | preview | leave]  this machine's seat in a team
  settings.py uninstall [--apply]  undo what CTO added outside its folder (dry run first)

Email, the status line, rule packs and the licence are driven by the
/token-coach:settings command, because each of those edits a file or sends
mail and asks the user first.
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CONFIG = os.path.join(BASE, "config.json")

LEVELS = {
    "on": "everything: the irreversible-step ask, context and cache alerts, prompt gaps on "
          "high-stakes work, one technique when it fits, the weekly digest, the caching note",
    "quiet": "only the irreversible-step ask, the 85% context alert and the cold-cache alert",
    "off": "silent; usage is still measured locally, so nothing is lost if you turn it back on",
}


def jload(path, default):
    try:
        with open(path) as f:
            v = json.load(f)
        return v if isinstance(v, type(default)) else default   # a list where a dict belongs is corrupt
    except (OSError, ValueError):
        return default


def write_config(**kv):
    cfg = jload(CONFIG, {})
    cfg.update(kv)
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=1)


def current_level(cfg):
    if os.environ.get("TOKEN_COACH_QUIET"):
        return "off"
    lv = cfg.get("level")
    if lv in LEVELS:
        return lv
    return "off" if cfg.get("nudge") is False else "on"


def statusline_installed():
    s = jload(os.path.join(os.path.expanduser("~"), ".claude", "settings.json"), {})
    cmd = json.dumps(s.get("statusLine") or "")
    return "token-coach" in cmd


def state():
    import corpus
    cfg = jload(CONFIG, {})
    try:
        import mailer
        c = mailer.creds()
        email = ("on" if mailer.enabled() else "off") + (
            "" if not mailer.missing_fields(c) else " (not configured)")
    except Exception:
        email = "unknown"
    st = corpus.status()
    checked = (time.strftime("%Y-%m-%d", time.localtime(st["checked_at"]))
               if st.get("checked_at") else "never")
    try:
        import entitlement
        licence = "not needed: this build is free" if not entitlement.LICENSING_ENABLED else "see `settings license`"
    except Exception:
        licence = "unknown"
    try:
        import outcomes
        sharing = outcomes.status_line()
    except Exception:
        sharing = "off"
    lv = current_level(cfg)
    return {
        "level": lv, "level_means": LEVELS[lv],
        "email_digest": email,
        "statusline": "installed" if statusline_installed() else "not installed",
        "technique_updates": f"{st['sync']} (corpus {corpus.active_version()}, last check {checked}"
                             + (f": {st['last_status']}" if st.get("last_status") else "") + ")",
        "outcome_sharing": sharing,
        "holdout": ("off: every tip is shown" if cfg.get("holdout") is False
                    else "on: 1 in 5 tips is held back, unseen, to check the others work"),
        "licence": licence,
        "data_folder": BASE,
    }


def main():
    args = sys.argv[1:]
    cmd = args[0] if args and not args[0].startswith("--") else "show"
    if cmd == "show":
        s = state()
        if "--json" in args:
            print(json.dumps(s, indent=1))
            return 0
        print("CTO SETTINGS\n")
        print(f"  speaks up          {s['level']}: {s['level_means']}")
        print(f"  email digest       {s['email_digest']}")
        print(f"  status line        {s['statusline']}")
        print(f"  technique updates  {s['technique_updates']}")
        print(f"  outcome sharing    {s['outcome_sharing']}")
        print(f"  holdout            {s['holdout']}")
        print(f"  licence            {s['licence']}")
        print(f"  your data          {s['data_folder']} (never leaves this machine)")
        return 0
    if cmd == "level":
        lv = args[1] if len(args) > 1 else ""
        if lv not in LEVELS:
            print("usage: cto settings level on|quiet|off", file=sys.stderr)
            return 2
        write_config(level=lv, nudge=(lv != "off"))
        print(f"CTO now speaks up: {lv}. That means {LEVELS[lv]}.")
        return 0
    if cmd == "sync":
        sub = args[1] if len(args) > 1 else ""
        if sub in ("on", "off"):
            write_config(sync=(sub == "on"))
            print(f"technique and price updates: {sub}."
                  + ("" if sub == "on" else " CTO keeps using the corpus it has."))
            return 0
        if sub == "now":
            import corpus
            r = corpus.sync(force=True)
            print(f"technique and price updates: {r['status']} ({r['detail']})")
            return 0 if r["status"] in ("updated", "current", "off") else 1
        print("usage: cto settings sync on|off|now", file=sys.stderr)
        return 2
    if cmd == "holdout":
        sub = args[1] if len(args) > 1 else ""
        if sub in ("on", "off"):
            write_config(holdout=(sub == "on"))
            print("holdout: " + ("on. 1 in 5 tips is held back, unseen, so CTO can check "
                                 "the rest actually help." if sub == "on"
                                 else "off. Every tip is shown; CTO can no longer check "
                                      "whether its tips help you."))
            return 0
        print("usage: cto settings holdout on|off", file=sys.stderr)
        return 2
    if cmd == "share":
        return subprocess.run([sys.executable, os.path.join(HERE, "outcomes.py")] + args[1:]).returncode
    if cmd == "team":
        return subprocess.run([sys.executable, os.path.join(HERE, "team.py")] + args[1:]).returncode
    if cmd == "uninstall":
        return subprocess.run([sys.executable, os.path.join(HERE, "uninstall.py")] + args[1:]).returncode
    print(f"settings: unknown '{cmd}'. Try: show | level on|quiet|off | sync on|off|now | share | team ... | uninstall",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
