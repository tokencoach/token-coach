#!/usr/bin/env python3
"""CTO triage — decide what matters right now, from local state only.

The front door's job is to answer "what should I do?" without making anyone
read a menu of nineteen commands. Every signal below is computed from data
already on disk, so routing costs zero model tokens.

Scoring is urgency x confidence: a finding only ranks if the data supports it.
When nothing is wrong the honest output is "nothing needs attention", not a
manufactured suggestion.

Usage: triage.py [--json]
"""
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOME = os.path.expanduser("~")
CWD = os.getcwd()
BASE = os.path.join(HOME, ".claude", "token-coach")


def jload(p, d=None):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return d if d is not None else {}


def history():
    by_id = {}
    try:
        with open(os.path.join(BASE, "history.jsonl"), errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                k = e.get("session_id") or e.get("logged_at")
                if k:
                    by_id[k] = e
    except OSError:
        return []
    out = []
    for e in by_id.values():
        try:
            e["_ts"] = datetime.fromisoformat(e["logged_at"]).timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        out.append(e)
    return sorted(out, key=lambda e: e["_ts"])


def size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def triage():
    """→ list of {score, cmd, why, fix}. Higher score = more urgent."""
    f = []                                   # findings
    hist = history()
    recent = [e for e in hist
              if e["_ts"] >= (datetime.now() - timedelta(days=14)).timestamp()]

    # ---------- onboarding state ----------
    if not hist:
        f.append((95, "/token-coach:cto spend",
                  "no session history yet",
                  "run it once to see what you have actually been spending"))
        return sorted(f, reverse=True)

    settings = jload(os.path.join(HOME, ".claude", "settings.json"))
    if not settings.get("statusLine"):
        f.append((70, "/token-coach:settings statusline",
                  "the always-visible counter is not installed",
                  "one command; shows context %, cache warmth and cost while you work"))

    # ---------- money signals ----------
    days = {}
    for e in recent:
        d = (e.get("logged_at") or "")[:10]
        if d:
            days[d] = days.get(d, 0.0) + float(e.get("cost") or 0)
    if len(days) >= 4:
        vals = sorted(days.items())
        last = vals[-1][1]
        prior = [v for _, v in vals[:-1]]
        avg = sum(prior) / len(prior) if prior else 0
        if avg > 0.5 and last > 2.5 * avg:
            f.append((90, "/token-coach:cto trends",
                      f"last active day cost ${last:.2f}, about {last/avg:.1f}x your recent average",
                      "see whether that was more work or worse habits"))

    # ---------- cache health ----------
    prompt = sum(int(e.get("prompt") or 0) for e in recent)
    if prompt:
        warm = sum(float(e.get("read_share") or 0) * int(e.get("prompt") or 0)
                   for e in recent) / prompt
        if warm < 0.6:
            f.append((85, "/token-coach:cto spend",
                      f"cache is running cold ({warm*100:.0f}% of prompt tokens read from cache)",
                      "work inside the cache lifetime (an hour on a plan, five minutes on an "
                      "API key); resume with `claude --continue` instead of starting fresh"))
    try:
        import cache_report
        idle = cache_report.analyse(7)["causes"]["idle"]
        if idle["n"] >= 5 and idle["tokens"] >= 2_000_000:
            f.append((70, "/token-coach:cto cache",
                      f"{idle['n']} replies this week re-read a whole conversation after its cache "
                      f"expired ({idle['tokens']/1e6:.1f}M tokens)",
                      "before a long break in a big session, write a handoff note and /clear"))
    except Exception:
        pass

    # ---------- context weight ----------
    heavy = [e for e in recent
             if float(e.get("end_context") or 0) > 0.7 * float(e.get("window") or 200_000)]
    if len(heavy) >= max(2, len(recent) * 0.3):
        f.append((80, "/token-coach:handoff",
                  f"{len(heavy)} of {len(recent)} recent sessions ended above 70% of the window",
                  "write a resume note, then /clear — every turn near the ceiling re-sends everything"))

    # ---------- model mix ----------
    prem = tot = 0.0
    for e in recent:
        for m, c in (e.get("models") or {}).items():
            tot += c
            if any(k in m for k in ("opus", "fable", "mythos")):
                prem += c
    if tot > 5 and prem / tot > 0.85:
        f.append((65, "/token-coach:task",
                  f"{prem/tot*100:.0f}% of recent spend is on premium models",
                  "plan the next task through CTO — mechanical work runs fine a tier down"))

    # ---------- standing overhead ----------
    munged = re.sub(r"[^A-Za-z0-9]", "-", CWD)
    tier1 = sum(size(p) for p in (
        os.path.join(HOME, ".claude", "CLAUDE.md"),
        os.path.join(CWD, "CLAUDE.md"),
        os.path.join(CWD, "AGENTS.md"),
        os.path.join(HOME, ".claude", "projects", munged, "memory", "MEMORY.md"))) // 4
    if tier1 > 2000:
        f.append((60, "/token-coach:cto modernize",
                  f"~{tier1:,} tokens of instructions load on every session",
                  "find the parts written for older models that no longer earn their place"))

    # ---------- connections / secrets ----------
    for path, scope in ((os.path.join(CWD, ".mcp.json"), "project"),
                        (os.path.join(HOME, ".claude.json"), "user")):
        cfg = jload(path)
        servers = dict(cfg.get("mcpServers") or {})
        if scope == "user":
            servers.update(((cfg.get("projects") or {}).get(CWD) or {}).get("mcpServers") or {})
        for name, spec in servers.items():
            blob = json.dumps(spec if isinstance(spec, dict) else {})
            if re.search(r'"(api[_-]?key|token|secret|authorization)"\s*:\s*"[^"]{8,}"', blob, re.I) \
                    or re.search(r'X-Goog-Api-Key|Bearer\s+\S{12,}', blob, re.I):
                # security outranks cost: this is the one finding that can hurt
                # beyond the token bill
                f.append((92, "/token-coach:cto connections",
                          f"MCP server '{name}' holds a credential in plaintext config",
                          "rotate it if it has ever been exposed; prefer an env-var reference"))
                break
        if servers:
            f.append((45, "/token-coach:cto connections",
                      f"{len(servers)} MCP server(s) reachable — their tools sit in context every turn",
                      "see the map and disable any you do not use in this project"))
            break

    # ---------- personalization not yet used ----------
    if not os.path.exists(os.path.join(BASE, "profile.md")) and len(hist) >= 5:
        f.append((55, "/token-coach:cto my habits",
                  f"{len(hist)} sessions logged but no profile built",
                  "turn that history into personal rules based on how you actually work"))

    # ---------- did the advice work ----------
    if os.path.exists(os.path.join(BASE, "ledger.jsonl")):
        f.append((40, "/token-coach:cto did it pay off",
                  "recommendations are recorded and waiting to be graded",
                  "see which ones were followed by a real change in the numbers"))

    return sorted(f, reverse=True)


def main():
    items = triage()
    if "--json" in sys.argv:
        print(json.dumps([{"score": s, "cmd": c, "why": w, "fix": x} for s, c, w, x in items], indent=1))
        return
    hist = history()
    spend = sum(float(e.get("cost") or 0) for e in hist
                if e["_ts"] >= (datetime.now() - timedelta(days=7)).timestamp())
    try:
        import units
        week = units.label(spend)
    except Exception:
        week = f"${spend:.2f}"
    print(f"CTO TRIAGE · {len(hist)} sessions logged · {week} in the last 7 days")
    if not items:
        print("\n  Nothing needs attention: cache warm, context contained, model mix sane.")
        print("  Reach for /token-coach:task before your next big task.")
        return
    print()
    for score, cmd, why, fix in items[:4]:
        flag = "!!" if score >= 80 else ("*" if score >= 60 else "-")
        print(f"  {flag} {why}")
        print(f"     {fix}")
        print(f"     → {cmd}")
    if len(items) > 4:
        print(f"\n  ({len(items) - 4} lower-priority item(s) not shown)")


if __name__ == "__main__":
    main()
