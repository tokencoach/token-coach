#!/usr/bin/env python3
"""How CTO talks about money: the billing mode, and the words for a cost.

Every dollar CTO computes is API-equivalent value at list prices. That is a
real bill only for someone paying per token (an API key, OpenRouter). On a Pro
or Max plan it is not what they pay: a $20 subscriber reading "this session
cost $14.83" is being told something false. So the always-on surfaces (the
statusline, in-session nudges, session-start notes) never show a subscriber a
dollar figure; they use relative units instead. On-demand reports keep their
numbers but say plainly that they are API-equivalent, never a bill.

Billing mode, first match wins:
  1. config.json "plan", set with `units.py set-plan` (or /token-coach:plan)
  2. a per-token route in the environment: an API key (Claude Code bills the key
     even when a subscription login also exists), a gateway token, Bedrock,
     Vertex, or a base URL pointing at OpenRouter: api
  3. Claude Code's own account record: ~/.claude.json oauthAccount
     organizationType, rate-limit tier and the extra-usage switch. Only those
     fields are read, and only the derived plan name is kept.
  4. unknown, which is worded like a subscriber (relative units first)
ANTHROPIC_BASE_URL on its own is NOT a signal: the desktop app sets it for
subscribers too.

  units.py                    show the detected mode and where it came from
  units.py set-plan PLAN      pro | max5 | max20 | team | api | <monthly $>
  units.py clear-plan         go back to detection
"""
import json
import os
import statistics
import sys

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CONFIG = os.path.join(BASE, "config.json")
HISTORY = os.path.join(BASE, "history.jsonl")
MEDIAN_CACHE = os.path.join(BASE, "units_cache.json")

# Monthly price only where verified (plan_advisor.PLANS). Max 20x is left
# without one: claude.com/pricing has shown the same figure for 5x and 20x, and
# a guessed fee would make every "x your plan fee" line wrong.
NAMED = {"pro": ("Pro", 20.0), "max5": ("Max 5x", 100.0), "max20": ("Max 20x", None),
         "team": ("Team", None)}

_cached = None


def _jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


PER_TOKEN_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                 "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")


def _per_token_env():
    """The environment variable that routes billing per token, or None."""
    for k in PER_TOKEN_ENV:
        if os.environ.get(k) and os.environ.get(k) not in ("0", "false"):
            return k
    if "openrouter" in (os.environ.get("ANTHROPIC_BASE_URL") or "").lower():
        return "ANTHROPIC_BASE_URL (OpenRouter)"
    return None


def _extra_usage():
    acct = (_jload(os.path.join(os.path.expanduser("~"), ".claude.json"), {}) or {}).get("oauthAccount")
    return bool(isinstance(acct, dict) and acct.get("hasExtraUsageEnabled"))


def _from_account():
    """(plan name, price) from Claude Code's account record, or None."""
    acct = (_jload(os.path.join(os.path.expanduser("~"), ".claude.json"), {}) or {}).get("oauthAccount")
    if not isinstance(acct, dict):
        return None
    org = str(acct.get("organizationType") or "").lower()
    tier = " ".join(str(acct.get(k) or "") for k in ("organizationRateLimitTier",
                                                      "userRateLimitTier")).lower()
    if "max" in org:
        return NAMED["max20"] if "20x" in tier else NAMED["max5"]
    if "pro" in org:
        return NAMED["pro"]
    if any(w in org for w in ("team", "enterprise")):
        return NAMED["team"]
    return None


def billing():
    """→ {"mode": subscription|api|unknown, "plan": name|None, "price": $|None, "source"}."""
    global _cached
    if _cached is not None:
        return _cached
    plan = (_jload(CONFIG, {}) or {}).get("plan")
    if isinstance(plan, dict) and plan.get("mode") in ("subscription", "api"):
        _cached = {"mode": plan["mode"], "plan": plan.get("name"), "price": plan.get("price"),
                   "source": "config"}
        return _cached
    env = _per_token_env()
    if env:
        _cached = {"mode": "api", "plan": None, "price": None, "source": env}
        return _cached
    found = _from_account()
    if found:
        # Extra usage bills per token past the plan's limits: still a subscriber,
        # but the dollars past the limit are real, and the report note says so.
        _cached = {"mode": "subscription", "plan": found[0], "price": found[1],
                   "source": "Claude Code account", "extra_usage": _extra_usage()}
        return _cached
    _cached = {"mode": "unknown", "plan": None, "price": None, "source": None}
    return _cached


def pays_per_token():
    """True only when dollars are the user's real bill."""
    return billing()["mode"] == "api"


def label(usd, fmt="{:,.2f}"):
    """A dollar figure for a report: plain for API users, labelled otherwise."""
    s = "$" + fmt.format(usd)
    return s if pays_per_token() else f"{s} API-equivalent"


def report_note():
    """One line for the top of an on-demand report, or "" for API users."""
    if pays_per_token():
        return ""
    b = billing()
    plan = f"your {b['plan']} plan" if b["plan"] else "a subscription"
    note = (f"Dollar figures are API-equivalent value at list prices, not what you pay "
            f"on {plan}. Read them as size, not as a bill.")
    if b.get("extra_usage"):
        note += " Extra usage is on, so use past your plan's limits is billed per token."
    return note


def median_session_cost():
    """Median API-equivalent cost of the last 50 logged sessions, or None under 5.
    Cached against the history file's mtime: the statusline runs on every render."""
    try:
        mtime = os.path.getmtime(HISTORY)
    except OSError:
        return None
    c = _jload(MEDIAN_CACHE, {})
    if c.get("mtime") == mtime:
        return c.get("median")
    costs = []
    try:
        with open(HISTORY, errors="replace") as f:
            for line in f.readlines()[-50:]:
                try:
                    costs.append(float(json.loads(line).get("cost") or 0))
                except ValueError:
                    continue
    except OSError:
        return None
    costs = [x for x in costs if x > 0]
    med = statistics.median(costs) if len(costs) >= 5 else None
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(MEDIAN_CACHE, "w") as f:
            json.dump({"mtime": mtime, "median": med}, f)
    except OSError:
        pass
    return med


def relative(usd):
    """'1.6x your usual session', or None when there is no baseline yet."""
    med = median_session_cost()
    if not med:
        return None
    r = usd / med
    if r < 0.1:
        return "well under your usual session"
    return f"{r:.1f}x your usual session"


def set_plan(arg):
    a = (arg or "").strip().lower().lstrip("$")
    if a == "api":
        plan = {"mode": "api"}
    elif a in NAMED:
        plan = {"mode": "subscription", "name": NAMED[a][0], "price": NAMED[a][1]}
    else:
        try:
            price = float(a)
        except ValueError:
            return f"not a plan: {arg!r} (pro, max5, max20, team, api, or a monthly price)"
        if not 0 < price < 100_000:
            return f"not a plan price: {arg!r}"
        plan = {"mode": "subscription", "name": None, "price": price}
    cfg = _jload(CONFIG, {}) or {}
    cfg["plan"] = plan
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=1)
    return None


def main():
    args = sys.argv[1:]
    if args[:1] == ["set-plan"] and len(args) > 1:
        err = set_plan(args[1])
        print(err or "plan saved")
        return 1 if err else 0
    if args[:1] == ["clear-plan"]:
        cfg = _jload(CONFIG, {}) or {}
        cfg.pop("plan", None)
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump(cfg, f, indent=1)
        print("plan cleared; detecting again")
        return 0
    b = billing()
    print(f"billing: {b['mode']}" + (f" ({b['plan']})" if b["plan"] else "")
          + (f", ${b['price']:,.0f}/mo" if b["price"] else "")
          + (f" · from {b['source']}" if b["source"] else ""))
    print("dollars shown as: " + ("your real cost" if pays_per_token()
                                   else "API-equivalent size, never as a bill"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
