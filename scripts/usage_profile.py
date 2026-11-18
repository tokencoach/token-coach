#!/usr/bin/env python3
"""token-coach: personal usage profile — behavioral patterns mined from local
Claude Code transcripts, plus data-driven personal rules.

This is the "understand the black box" layer: not just what you spent, but the
HABITS behind the spend — session rhythm, cache behavior, model habits,
prompting patterns — and personalized CLAUDE.md-ready rules derived from them.

Usage: usage_profile.py [days] [--write]
  days     lookback window (default 30)
  --write  save profile.md + profile.json to ~/.claude/token-coach/
           (the "supermemory": shared across every project on this machine)

Entirely local. No network. Costs are API-equivalent value.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from glob import glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from usage_report import (cost_of, load_records, parse_ts, price_for,
                          short_project, tok, usd, window_for)

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
SHORT_PROMPT, PASTE_DUMP = 80, 6000
GAP_5M, GAP_1H, RESTART_GAP = 300, 3600, 1800


def median(xs):
    if not xs:
        return 0
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def scan_user_side(since, keep_text=False):
    """Second lightweight pass: user prompts, interrupts, compactions.
    keep_text=True returns the prompt texts instead of their lengths."""
    prompts, interrupts, compactions = [], 0, 0
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    for path in glob(os.path.join(root, "*", "*.jsonl")):
        try:
            if since and os.path.getmtime(path) < since:
                continue
        except OSError:
            continue
        try:
            fh = open(path, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if "compact_boundary" in line or '"isCompactSummary":true' in line:
                    compactions += 1
                    continue
                if '"type":"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "user" or d.get("isMeta"):
                    continue
                ts = parse_ts(d.get("timestamp"))
                if since and (ts is None or ts < since):
                    continue
                c = (d.get("message") or {}).get("content")
                text = None
                if isinstance(c, str):
                    text = c
                elif isinstance(c, list):
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                        text = None
                    else:
                        text = " ".join(b.get("text", "") for b in c
                                        if isinstance(b, dict) and b.get("type") == "text")
                if not text:
                    continue
                t = text.strip()
                if t.startswith("[Request interrupted"):
                    interrupts += 1
                elif t and not t.startswith(("<command-", "<local-command", "Caveat:", "<system-reminder")):
                    prompts.append(t if keep_text else len(t))
    return prompts, interrupts, compactions


def build(days):
    since = (datetime.now() - timedelta(days=days)).timestamp()
    recs = list(load_records(since))
    sessions = {}
    for r in recs:
        s = sessions.setdefault((r["project"], r["session"]), {
            "ts": [], "cost": 0.0, "side_cost": 0.0, "models": {},
            "prompt": 0, "cr": 0, "end_ctx": 0, "window": 200_000})
        c = cost_of(r)
        s["cost"] += c
        s["models"][r["model"]] = s["models"].get(r["model"], 0.0) + c
        s["prompt"] += r["inp"] + r["cr"] + r["c5"] + r["c1"]
        s["cr"] += r["cr"]
        s["ts"].append(r["ts"])
        if r["side"]:
            s["side_cost"] += c
        else:
            s["end_ctx"] = r["inp"] + r["cr"] + r["c5"] + r["c1"] + r["out"]
            s["window"] = window_for(r["model"])
    prompts, interrupts, compactions = scan_user_side(since)
    return recs, sessions, prompts, interrupts, compactions, since


def main():
    days, write = 30, False
    for a in sys.argv[1:]:
        if a == "--write":
            write = True
        elif a.isdigit():
            days = int(a)
    recs, sessions, prompts, interrupts, compactions, since = build(days)
    now = datetime.now()
    out_lines = []
    say = out_lines.append

    say(f"TOKEN-COACH USAGE PROFILE · last {days}d · generated {now:%Y-%m-%d %H:%M} · local only")
    if not recs:
        say("  no usage found in this window")
        print("\n".join(out_lines))
        return

    total = sum(cost_of(r) for r in recs)
    wk_now = sum(cost_of(r) for r in recs if r["ts"] >= (now - timedelta(days=7)).timestamp())
    wk_prev = sum(cost_of(r) for r in recs
                  if (now - timedelta(days=14)).timestamp() <= r["ts"] < (now - timedelta(days=7)).timestamp())
    trend = f" · this week {usd(wk_now)} vs prior {usd(wk_prev)}" if wk_prev > 0.01 else ""
    say(f"\nHEADLINE  {usd(total)} across {len(sessions)} sessions, {len(recs)} API calls{trend}")

    # rhythm — "active time" caps inter-call gaps at 5 min so multi-day
    # resumed sessions don't report wall-clock as work time
    actives = []
    for s in sessions.values():
        ts_sorted = sorted(s["ts"])
        actives.append(sum(min(b - a, 300) for a, b in zip(ts_sorted, ts_sorted[1:])))
    hours = {}
    for r in recs:
        h = datetime.fromtimestamp(r["ts"]).hour
        hours[h] = hours.get(h, 0) + 1
    busy = sorted(hours.items(), key=lambda kv: -kv[1])[:3]
    active_days = len({datetime.fromtimestamp(r["ts"]).date() for r in recs})
    say(f"RHYTHM    {active_days} active days · median session ~{median(actives)/60:.0f} min active, "
        f"{median([len(s['ts']) for s in sessions.values()]):.0f} calls · "
        f"busiest hours {', '.join(f'{h:02d}:00' for h, _ in busy)}")

    # projects
    proj = {}
    for r in recs:
        proj[r["project"]] = proj.get(r["project"], 0.0) + cost_of(r)
    top = sorted(proj.items(), key=lambda kv: -kv[1])[:3]
    say("PROJECTS  " + " · ".join(f"{short_project(p)} {usd(c)}" for p, c in top))

    # models
    per_model = {}
    for r in recs:
        per_model[r["model"]] = per_model.get(r["model"], 0.0) + cost_of(r)
    prem = sum(c for m, c in per_model.items() if price_for(m)[0] >= 5.0)
    prem_share = prem / total if total else 0
    side = sum(s["side_cost"] for s in sessions.values())
    say("MODELS    " + " · ".join(
        f"{m.replace('claude-', '')} {100*c/total:.0f}%" for m, c in
        sorted(per_model.items(), key=lambda kv: -kv[1])) +
        f" · premium share {prem_share*100:.0f}% · subagent share {100*side/total if total else 0:.1f}%")

    # cache behavior
    tot_prompt = sum(s["prompt"] for s in sessions.values())
    tot_cr = sum(s["cr"] for s in sessions.values())
    read_share = tot_cr / tot_prompt if tot_prompt else 0
    gaps5 = gaps1 = 0
    for s in sessions.values():
        ts = sorted(s["ts"])
        for a, b in zip(ts, ts[1:]):
            if b - a > GAP_1H:
                gaps1 += 1
            elif b - a > GAP_5M:
                gaps5 += 1
    restarts = 0
    by_proj = {}
    for (p, _), s in sessions.items():
        by_proj.setdefault(p, []).append((min(s["ts"]), max(s["ts"])))
    for spans in by_proj.values():
        spans.sort()
        for (a1, a2), (b1, _) in zip(spans, spans[1:]):
            if 0 <= b1 - a2 < RESTART_GAP:
                restarts += 1
    say(f"CACHE     read share {read_share*100:.0f}% · in-session gaps: {gaps5} over 5min, "
        f"{gaps1} over 1h · quick same-project restarts: {restarts}")

    # context
    heavy = [s for s in sessions.values() if s["end_ctx"] > 0.6 * s["window"]]
    med_end = median([s["end_ctx"] / s["window"] for s in sessions.values()])
    comp_note = f" · compactions: {compactions}" if compactions else ""
    say(f"CONTEXT   median end-of-session {med_end*100:.0f}% of window · "
        f"sessions ending >60%: {len(heavy)}/{len(sessions)}{comp_note}")

    # prompting
    if prompts:
        shorts = sum(1 for p in prompts if p < SHORT_PROMPT) / len(prompts)
        dumps = sum(1 for p in prompts if p > PASTE_DUMP)
        say(f"PROMPTING {len(prompts)} prompts · median {median(prompts):.0f} chars · "
            f"under {SHORT_PROMPT} chars: {shorts*100:.0f}% · paste-dumps >{PASTE_DUMP//1000}k chars: "
            f"{dumps} · interrupts (Esc): {interrupts}")
    else:
        shorts, dumps = 0, 0

    # ------- personalized rules -------
    rules = []
    if prem_share > 0.85 and total > 5:
        rules.append(f"Route mechanical work (renames, boilerplate, summaries, commit messages) to a "
                     f"cheaper model or the scout/distiller agents — {prem_share*100:.0f}% of your "
                     f"{usd(total)} went to premium models.")
    if read_share < 0.65 and tot_prompt > 500_000:
        rules.append(f"Work in bursts inside the cache TTL and resume instead of restarting — cache "
                     f"read share is {read_share*100:.0f}% (healthy ≥70%); every cold start re-writes "
                     f"context at 1.25-2x price.")
    if restarts >= 3:
        rules.append(f"Prefer resuming the previous session over starting fresh on the same task "
                     f"({restarts} same-project restarts within 30 min — each one rebuilt the cache from zero).")
    if len(heavy) >= max(2, len(sessions) * 0.3):
        rules.append(f"/clear between unrelated tasks — {len(heavy)} of {len(sessions)} sessions ended "
                     f"above 60% of the context window, taxing every turn near the end.")
    if prompts and shorts > 0.35:
        rules.append(f"Pair short asks with one success criterion and one non-goal — {shorts*100:.0f}% "
                     f"of your prompts are under {SHORT_PROMPT} chars, the profile of vague asks that "
                     f"trigger retry loops.")
    if dumps >= 3:
        rules.append(f"Reference file paths instead of pasting contents ({dumps} pastes over "
                     f"{PASTE_DUMP//1000}k chars found — pasted text is re-sent every turn afterwards).")
    if interrupts == 0 and len(recs) > 100:
        rules.append("Press Esc the moment a turn goes wrong — zero interrupts in this window "
                     "suggests bad turns run to completion at 5x output price.")
    if total > 10 and side / total < 0.02:
        rules.append("Use the scout/distiller subagents for wide exploration — subagent share is "
                     f"{100*side/total:.1f}%, so raw search output is landing in (and taxing) your main context.")
    say("\nSUGGESTED PERSONAL RULES  (paste into ~/.claude/CLAUDE.md — each is derived from your data)")
    if rules:
        for rule in rules[:6]:
            say(f"  - {rule}")
    else:
        say("  - Habits look healthy: warm cache, sane model mix, contained contexts. Re-run monthly.")

    report = "\n".join(out_lines)
    print(report)

    if write:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(os.path.join(BASE, "profile.md"), "w") as f:
            f.write(report + "\n")
        stats = {"generated_at": now.isoformat(timespec="seconds"), "days": days,
                 "total_cost": round(total, 2), "sessions": len(sessions), "calls": len(recs),
                 "premium_share": round(prem_share, 3), "cache_read_share": round(read_share, 3),
                 "restarts_quick": restarts, "heavy_context_sessions": len(heavy),
                 "short_prompt_share": round(shorts, 3), "paste_dumps": dumps,
                 "interrupts": interrupts, "subagent_share": round(side / total, 4) if total else 0,
                 "rules": rules[:6]}
        with open(os.path.join(BASE, "profile.json"), "w") as f:
            json.dump(stats, f, indent=1)
        print(f"\nprofile written to {tilde(BASE)}/profile.md + profile.json (shared across all projects)")


def tilde(p):
    return p.replace(os.path.expanduser("~"), "~")


if __name__ == "__main__":
    main()
