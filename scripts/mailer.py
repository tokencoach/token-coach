#!/usr/bin/env python3
"""token-coach mailer — optional SMTP delivery for the weekly digest.

DEFAULT: OFF (mailer_enabled unset/false in config.json). With it off, this
file never makes a network call and the in-session weekly digest keeps working
exactly as before: the mailer is a second, opt-in channel for the
same content, not a replacement.

Credential precedence:
  1. Environment: TOKEN_COACH_SMTP_HOST/PORT/USER, TOKEN_COACH_DIGEST_TO.
     Never the password: a credential read from the shell environment and sent
     to a server is what the plugin directory's review holds, and Claude Code's
     secure store (2) is the better home for it anyway.
  2. Claude Code's plugin settings (userConfig in plugin.json: email_to,
     smtp_host, smtp_user, smtp_password). The easy way: Claude Code asks for
     them when the plugin is enabled, keeps the password in the system's secure
     credential store, and hands them to CTO's hooks as CLAUDE_PLUGIN_OPTION_*.
     Only hook processes receive them, so the automatic weekly send sees them
     and a command run in chat does not.
  3. ~/.claude/token-coach/mailer.json (chmod 600)

The SMTP password is deliberately NOT settable via `set` below — a value
passed as a command argument would flow through the chat transcript and the
model context on its way here. It goes into Claude Code's plugin settings
(secure store) or into mailer.json directly, by the user, in a text editor.

Commands:
  status          show config (host/user/to; password masked) and on/off state
  set k=v ...     write host/port/user/to into mailer.json (0600); no pass=
  on / off        toggle mailer_enabled in config.json
  test            send a short test message to confirm SMTP works
  send [--auto]   compose + send this week's digest now (--auto: silent, at most weekly)
"""
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CONFIG_PATH = os.path.join(BASE, "config.json")
CRED_PATH = os.path.join(BASE, "mailer.json")
ENV = {"host": "TOKEN_COACH_SMTP_HOST", "port": "TOKEN_COACH_SMTP_PORT",
       "user": "TOKEN_COACH_SMTP_USER", "to": "TOKEN_COACH_DIGEST_TO"}   # no password: see above
FIELDS = ("host", "port", "user", "pass", "to")
SETTABLE = ("host", "port", "user", "to")   # "pass" is deliberately excluded
PLUGIN_OPTION = {"host": "CLAUDE_PLUGIN_OPTION_SMTP_HOST", "user": "CLAUDE_PLUGIN_OPTION_SMTP_USER",
                 "pass": "CLAUDE_PLUGIN_OPTION_SMTP_PASSWORD", "to": "CLAUDE_PLUGIN_OPTION_EMAIL_TO"}


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(path, d, mode=None):
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(path, "w") as f:
        json.dump(d, f, indent=1)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def creds():
    file = jload(CRED_PATH, {})
    return {k: (os.environ.get(ENV[k]) if k in ENV else None)
            or os.environ.get(PLUGIN_OPTION.get(k, "")) or file.get(k)
            for k in FIELDS}


def enabled():
    # Filling in "send to" in Claude Code's plugin settings is itself the opt-in.
    return bool(jload(CONFIG_PATH, {}).get("mailer_enabled")
                or os.environ.get(PLUGIN_OPTION["to"]))


def mask(v):
    return None if not v else (v[:2] + "***")


def missing_fields(c):
    return [k for k in ("host", "user", "pass", "to") if not c.get(k)]


def cmd_status():
    c = creds()
    miss = missing_fields(c)
    print(f"mailer: {'ON' if enabled() else 'OFF'} · "
          f"host={c.get('host') or '(unset)'} port={c.get('port') or 587} "
          f"user={c.get('user') or '(unset)'} pass={mask(c.get('pass')) or '(unset)'} "
          f"to={c.get('to') or '(unset)'}")
    if miss:
        print("If you filled in the email fields in Claude Code's plugin settings, they "
              "reach CTO's automatic weekly send only, so they do not show here.")
        rest = [k for k in miss if k != "pass"]
        print(f"missing: {', '.join(miss)}."
              + (f" Set {', '.join(rest)} with env vars ({', '.join(ENV[k] for k in rest)}) or "
                 f"`/token-coach:settings email set {' '.join(k + '=...' for k in rest)}`." if rest else "")
              + (" The password goes in Claude Code's plugin settings for CTO (kept in the system's "
                 f"secure store), or add \"pass\" to {CRED_PATH} yourself." if "pass" in miss else ""))


def cmd_set(pairs):
    file = jload(CRED_PATH, {})
    saw_pass = False
    for p in pairs:
        if "=" not in p:
            continue
        k, v = p.split("=", 1)
        k = k.strip().lower()
        if k == "pass":
            saw_pass = True
            continue
        if k in SETTABLE:
            file[k] = v.strip()
    jsave(CRED_PATH, file, 0o600)
    saved = [k for k in SETTABLE if k in file]
    print(f"Saved {', '.join(saved) if saved else '(nothing)'} to {CRED_PATH} (chmod 600).")
    if saw_pass:
        print(f"Password ignored here on purpose (it would pass through this chat). "
              f"Put it in Claude Code's plugin settings for CTO (kept in the system's secure "
              f"store), or add \"pass\": \"...\" to {CRED_PATH} yourself in a text editor.")


def cmd_toggle(on):
    cfg = jload(CONFIG_PATH, {})
    cfg["mailer_enabled"] = on
    jsave(CONFIG_PATH, cfg)
    print(f"mailer_enabled = {on}")
    if on:
        miss = missing_fields(creds())
        if miss:
            print(f"note: still missing {', '.join(miss)} — the weekly send will "
                  f"silently skip until `status` shows everything set.")


def _send(subject, body, c):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = c["user"]
    msg["To"] = c["to"]
    msg.set_content(body)
    port = int(c.get("port") or 587)
    host = c["host"]
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
            s.login(c["user"], c["pass"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(c["user"], c["pass"])
            s.send_message(msg)


def cmd_test():
    c = creds()
    miss = missing_fields(c)
    if miss:
        print(f"BLOCKED: missing {', '.join(miss)} — run `status` for how to set them.")
        return
    try:
        _send("token-coach mailer test",
              "This is a test from token-coach. If you got this, SMTP is "
              "configured correctly and the weekly digest will reach this inbox.",
              c)
        print(f"Sent test message to {c['to']}. Check the inbox (and spam folder).")
    except Exception as e:
        print(f"FAILED: {e.__class__.__name__}: {e}")


SENT_PATH = os.path.join(BASE, "mailer_state.json")
AUTO_MIN_GAP_S = 6 * 86400      # the automatic weekly send never fires twice in a week


def cmd_send(auto=False):
    """`send` emails this week's digest now. `send --auto` is what the weekly
    session-start check runs: silent, and skipped when a digest already went out
    in the last six days (so an old scheduled task and the hook cannot both send)."""
    import time
    if not enabled():
        if not auto:
            print("mailer is OFF: run `/token-coach:settings email on` (after `set` and a "
                  "successful `test`).")
        return
    c = creds()
    miss = missing_fields(c)
    if miss:
        if not auto:
            print(f"mailer is ON but missing {', '.join(miss)}: nothing sent. Run `status`.")
        return
    last = float(jload(SENT_PATH, {}).get("last_sent") or 0)
    if auto and time.time() - last < AUTO_MIN_GAP_S:
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from weekly_digest import compose
    body = compose()
    subject = body.splitlines()[0]
    try:
        _send(subject, body, c)
        try:
            with open(SENT_PATH, "w") as f:
                json.dump({"last_sent": time.time()}, f)
        except OSError:
            pass
        if not auto:
            print(f"Digest emailed to {c['to']}.")
    except Exception as e:
        if not auto:
            print(f"FAILED to send digest: {e.__class__.__name__}: {e}")


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    if cmd == "status":
        cmd_status()
    elif cmd == "set":
        cmd_set(args[1:])
    elif cmd == "on":
        cmd_toggle(True)
    elif cmd == "off":
        cmd_toggle(False)
    elif cmd == "test":
        cmd_test()
    elif cmd == "send":
        cmd_send(auto="--auto" in args)
    else:
        print("usage: mailer.py [status|set k=v ...|on|off|test|send]")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"mailer error ({e.__class__.__name__}): {e}")
    sys.exit(0)
