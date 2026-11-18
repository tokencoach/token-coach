#!/usr/bin/env python3
"""What should I do RIGHT NOW? The brain of the desk companion.

A plugin can only speak when spoken to. An always-on surface has to answer a
harder question continuously: given where this session actually is, what is the
single best next move? The interesting case is the one nobody advises on:

    the last turn went wrong. Do I rewind and edit that prompt, or do I send a
    correction on top of it?

Almost everyone sends the correction, and it is usually the expensive choice.
A correction keeps the bad turn in context AND adds the fix on top, so you pay
for both on every remaining turn of the session. Rewinding deletes the bad turn
outright. The trade is the work you would lose by rewinding, so the rule is a
threshold, not a slogan: rewind while few turns have been built on the mistake.

Reads the current transcript locally. No network, no writes.

  live.py [--json] [--transcript PATH]
"""
import json
import os
import re
import sys
import time
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    # One source of truth for the context window, synced from prices.json so a
    # new 1M model is a data update, not a code change in three places.
    from usage_report import window_for
except Exception:
    def window_for(model, ctx=0):
        big = ("fable", "mythos", "opus-5", "opus-4-6", "opus-4-7", "opus-4-8",
               "sonnet-4-6", "sonnet-5", "haiku-5-5", "[1m]")
        w = 1_000_000 if any(b in (model or "").lower() for b in big) else 200_000
        return 1_000_000 if ctx > w else w

# Rewinding is cheaper than correcting while this few turns sit on the mistake.
REWIND_TURNS = 3
COLD_CACHE = 0.50
SUB_TTL_MIN = 55          # subscription cache lifetime is an hour; leave margin


def newest_transcript():
    """Newest transcript for THIS project, never a different session's.

    Scoping to the current project's folder stops a concurrent session in
    another project (whose log happens to be the most recently written) from
    bleeding its context % into this one. Only when the project folder has no
    transcript at all do we fall back to the global newest.
    """
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    proj = os.path.join(root, re.sub(r"[^A-Za-z0-9]", "-", cwd))
    scoped = glob(os.path.join(proj, "*.jsonl"))
    if scoped:
        return max(scoped, key=os.path.getmtime)
    files = glob(os.path.join(root, "**", "*.jsonl"), recursive=True)
    return max(files, key=os.path.getmtime) if files else None


def read_tail(path, kb=512):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - kb * 1024))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def state(path):
    """Current context, cache warmth, idle time, and the last user prompt."""
    lines = read_tail(path)
    ctx = window = 0
    read_share = 1.0
    model = ""
    last_assistant_ts = 0.0
    turns_since_prompt = 0
    last_prompt = ""
    for line in reversed(lines):
        if '"usage"' in line and '"assistant"' in line and not ctx:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") != "assistant" or d.get("isSidechain"):
                continue
            msg = d.get("message") or {}
            u, model = msg.get("usage") or {}, (msg.get("model") or "")
            if not u or model in ("", "<synthetic>"):
                ctx = 0
                continue
            g = lambda k: int(u.get(k) or 0)
            ctx = (g("input_tokens") + g("cache_read_input_tokens")
                   + g("cache_creation_input_tokens") + g("output_tokens"))
            prompt_tok = ctx - g("output_tokens")
            read_share = (g("cache_read_input_tokens") / prompt_tok) if prompt_tok else 1.0
            window = window_for(model, ctx)
            last_assistant_ts = os.path.getmtime(path)
    # Walk forward for user prompts so "turns since" is counted, not guessed.
    prompts = []
    for line in lines:
        if '"type":"user"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "user" or d.get("isMeta"):
            continue
        c = (d.get("message") or {}).get("content")
        t = c if isinstance(c, str) else (
            " ".join(b.get("text", "") for b in c
                     if isinstance(b, dict) and b.get("type") == "text")
            if isinstance(c, list) else "")
        t = (t or "").strip()
        if t and len(t) > 12 and not t.startswith(("<", "Caveat:", "[Request")):
            prompts.append(t)
    if prompts:
        last_prompt = prompts[-1]
        turns_since_prompt = len(prompts)
    idle_min = (time.time() - last_assistant_ts) / 60 if last_assistant_ts else 0.0
    return {"ctx": ctx, "window": window or 200_000, "pct": (100.0 * ctx / window) if window else 0.0,
            "read_share": read_share, "model": model, "idle_min": idle_min,
            "last_prompt": last_prompt, "turns": turns_since_prompt}


def advise(s, task_changed=None, last_turn_wrong=False, turns_since_error=0):
    """→ [(priority, headline, why, do)] highest first."""
    out = []
    pct = s["pct"]

    if last_turn_wrong:
        if turns_since_error <= REWIND_TURNS:
            out.append((100, "Rewind and edit that prompt, do not correct it",
                        f"Only {turns_since_error} turn(s) sit on the mistake. A correction "
                        f"keeps the bad turn AND adds the fix, so you pay for both on every "
                        f"remaining turn. Rewinding deletes it.",
                        "Esc-Esc (or /rewind) back to that prompt, fix the prompt itself, resend."))
        else:
            out.append((100, "Correct forward, do not rewind now",
                        f"{turns_since_error} turns of real work sit on top of the mistake. "
                        f"Rewinding throws that away, which costs more than carrying the bad "
                        f"turn for the rest of the session.",
                        "Send a targeted correction naming what to ignore, then keep going."))

    if pct >= 85:
        out.append((90, "Finish the step, then hand off and clear",
                    f"Context is {pct:.0f}%. Auto-compact is close, and compaction reads the "
                    f"whole conversation to summarise it, so it is itself one of the most "
                    f"expensive requests in the session.",
                    "/token-coach:handoff, then /clear. Clearing costs nothing."))
    elif pct >= 70:
        if task_changed:
            out.append((80, "Clear, do not compact",
                        f"Context is {pct:.0f}% and the task has changed, so none of the old "
                        f"context is earning its keep. /clear is free; /compact is not.",
                        "/token-coach:handoff if you need the thread, then /clear."))
        else:
            out.append((75, "Compact early, and steer it",
                        f"Context is {pct:.0f}% and still on one task. Compacting now is "
                        f"cheaper than compacting at 95%, because the request is smaller.",
                        "/compact Focus on <the files and decisions that still matter>"))

    if s["read_share"] < COLD_CACHE and s["ctx"] > 100_000:
        out.append((70, "Cache went cold, resume rather than restart",
                    f"Only {s['read_share']*100:.0f}% of this prompt came from cache, so the "
                    f"turn paid the write premium on the whole context.",
                    "claude --continue (or --resume). A fresh `claude` re-writes everything."))

    if s["idle_min"] > SUB_TTL_MIN and s["ctx"] > 50_000:
        out.append((60, "You are near the cache lifetime",
                    f"Idle {s['idle_min']:.0f} min. The cached prefix lives an hour on a "
                    f"Pro/Max subscription, five minutes on an API key or usage credits.",
                    "Send the next message now, or finish the step first so the re-write "
                    "lands on a smaller context."))

    if not out:
        out.append((10, "Nothing needs attention",
                    f"Context {pct:.0f}%, cache {s['read_share']*100:.0f}%. Healthy.",
                    "Carry on."))
    return sorted(out, key=lambda x: -x[0])


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
COP, GRN, AMB = "\033[38;5;173m", "\033[32m", "\033[33m"


def main():
    args = sys.argv[1:]
    path = None
    if "--transcript" in args:
        try:
            path = args[args.index("--transcript") + 1]
        except IndexError:
            pass
    path = path or newest_transcript()
    if not path:
        print("\n  No Claude Code session found.\n")
        return
    s = state(path)
    wrong = "--wrong" in args
    since = 0
    if "--since" in args:
        try:
            since = int(args[args.index("--since") + 1])
        except (IndexError, ValueError):
            pass
    changed = "--new-task" in args
    tips = advise(s, task_changed=changed, last_turn_wrong=wrong, turns_since_error=since)

    if "--json" in args:
        print(json.dumps({"state": s, "advice": [
            {"priority": p, "headline": h, "why": w, "do": d} for p, h, w, d in tips]}, indent=2))
        return

    colour = GRN if s["pct"] < 50 else (AMB if s["pct"] < 80 else "\033[31m")
    print(f"\n  {BOLD}NOW{RESET}  {colour}{s['pct']:.0f}%{RESET} context "
          f"{DIM}({s['ctx']//1000}k/{s['window']//1000}k){RESET} · cache "
          f"{s['read_share']*100:.0f}% · idle {s['idle_min']:.0f}m\n")
    for i, (p, head, why, do) in enumerate(tips):
        mark = f"{COP}>{RESET}" if i == 0 else f"{DIM}·{RESET}"
        print(f"  {mark} {BOLD if i == 0 else ''}{head}{RESET}")
        print(f"    {DIM}{why}{RESET}")
        print(f"    {COP}do:{RESET} {do}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  live unavailable ({e})")
    sys.exit(0)
