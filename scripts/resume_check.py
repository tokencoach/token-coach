#!/usr/bin/env python3
"""CTO resume check: the one moment a cold cache can still be avoided.

Runs when a session is resumed (`--resume`, `--continue`, `/resume`). If the
session is big and its prompt cache has expired, the first message will re-read
all of it at full price. This is the last point where the user can choose:
carry on, or start clean from a note. So CTO says it once, to the user, before
they type.

It uses the numbers Claude Code hands a resume hook (2.1.251 or later):
`context_tokens`, `seconds_since_last_response`, `prompt_cache_likely_expired`
and `estimated_cache_write_usd`. On older versions those are absent and this
prints nothing. The message goes to the user as a `systemMessage`, not into
Claude's context, so it costs no tokens.

Silent when the cache is still warm, when the session is small, and at level
off.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
MIN_CONTEXT = 100_000        # below this the re-read is too small to interrupt for


def level():
    if os.environ.get("TOKEN_COACH_QUIET"):
        return "off"
    try:
        with open(os.path.join(BASE, "config.json")) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return "on"
    lv = cfg.get("level")
    return lv if lv in ("on", "quiet", "off") else ("off" if cfg.get("nudge") is False else "on")


def ago(seconds):
    if seconds >= 2 * 86400:
        return f"{seconds / 86400:.0f} days ago"
    if seconds >= 5400:
        return f"{seconds / 3600:.0f} hours ago"
    return f"{seconds / 60:.0f} minutes ago"


def message(data):
    """-> the line to show, or None."""
    if data.get("source") not in ("resume", "fork") or not data.get("prompt_cache_likely_expired"):
        return None
    try:
        ctx = int(data.get("context_tokens") or 0)
        gap = float(data.get("seconds_since_last_response") or 0)
        usd = float(data.get("estimated_cache_write_usd") or 0)
    except (TypeError, ValueError):
        return None
    if ctx < MIN_CONTEXT:
        return None
    try:
        import units
        per_token = units.pays_per_token()
    except Exception:
        per_token = False
    cost = (f", about ${usd:.2f}" if per_token and usd >= 0.01
            else ", which counts against your plan limits")
    return (f"CTO: this session holds {ctx // 1000}k tokens and its cache has expired (last reply "
            f"{ago(gap)}), so your first message re-reads all of it{cost}. Same task: carry on. "
            f"New task, or the gist is enough: /clear and start from a short note instead.")


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    if not isinstance(data, dict) or level() == "off":
        return
    msg = message(data)
    if msg:
        print(json.dumps({"systemMessage": msg}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass                       # a hook must never break a resume
