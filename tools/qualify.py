#!/usr/bin/env python3
"""Do you have anything worth optimising? — one file, no install, sends nothing.

Run this against your own Claude Code history. It reads transcripts that are
already on your disk, prints a verdict, and stops. There is no network call in
this file, nothing is uploaded, and the summary it prints contains no paths, no
project names, no prompts and no code — only aggregate numbers, so it is safe to
paste to someone.

  curl -fsSL <raw-url>/tools/qualify.py -o qualify.py && python3 qualify.py

Stdlib only. Python 3.8+.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from glob import glob

DAYS = 30
OVERRUN_AT = 0.85
CACHE_TARGET = 0.90
BIG_CONTEXT = ("fable", "mythos", "opus-4-6", "opus-4-7", "opus-4-8",
               "sonnet-4-6", "sonnet-5", "opus-5", "[1m]", "haiku-5-5")
# $/MTok (input, output). First substring match wins, so a specific fragment
# sits above any shorter one it contains. This file must stay standalone, so it
# keeps its own copy of the table; CTO's selfcheck fails if it drifts from
# skills/token-optimization/knowledge/prices.json. It once did: Sonnet 5 was
# priced at $3/$15 here for a week after the real table said $2/$10.
PRICES = [("fable-5-2", 8.0, 40.0), ("mythos-5-2", 8.0, 40.0), ("fable-5-1", 10.0, 50.0), ("mythos-5-1", 10.0, 50.0), ("fable-5", 10.0, 50.0),
          ("mythos", 10.0, 50.0), ("opus-5-6", 4.0, 20.0), ("opus-5-5", 4.0, 20.0), ("opus-5", 5.0, 25.0), ("opus-4-8", 5.0, 25.0),
          ("opus-4-7", 5.0, 25.0), ("opus-4-6", 5.0, 25.0), ("opus-4-5", 5.0, 25.0),
          ("opus", 15.0, 75.0), ("sonnet-5", 2.0, 10.0), ("sonnet", 3.0, 15.0),
          ("haiku-5-5", 0.1, 0.5), ("haiku-4-5", 1.0, 5.0), ("3-5-haiku", 0.8, 4.0),
          ("haiku", 0.25, 1.25)]
# a request whose prompt is over the threshold bills entirely at the higher rate
TIERS = (("haiku-5-5", 100_000, 0.5, 2.5),)
# cache reads bill at 0.1x input, except these; cache writes 1.25x (5 min) or 2x (1 hour)
CACHE_READ_OVERRIDE = (("fable-5-2", 0.025), ("mythos-5-2", 0.025),
                       ("fable-5-1", 0.025), ("mythos-5-1", 0.025),
                       ("opus-5-6", 0.05), ("opus-5-5", 0.05),
                       ("sonnet-5-5", 0.05), ("sonnet-5-6", 0.05))
PREMIUM_AT = 5.0


def price(model, prompt_tokens=0):
    m = (model or "").lower().replace(".", "-")   # OpenRouter ids use dots
    for frag, thr, ti, to in TIERS:
        if frag in m and prompt_tokens > thr:
            return ti, to
    for frag, i, o in PRICES:
        if frag in m:
            return i, o
    return 3.0, 15.0


def cache_read_x(model):
    m = (model or "").lower().replace(".", "-")
    for frag, x in CACHE_READ_OVERRIDE:
        if frag in m:
            return x
    return 0.1


def scan():
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    cut = (datetime.now() - timedelta(days=DAYS)).timestamp()
    sessions = []
    # Recursive: some transcripts sit one level deeper, and a flat glob silently
    # missed 19 of 52 files on the machine this was written on.
    files = glob(os.path.join(root, "**", "*.jsonl"), recursive=True)
    for path in files:
        try:
            if os.path.getmtime(path) < cut:
                continue
        except OSError:
            continue
        seen = set()
        cost = prompt = cache_read = 0.0
        end_ctx, window, calls = 0, 200_000, 0
        premium = 0.0
        try:
            fh = open(path, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line or '"assistant"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "assistant" or d.get("isSidechain"):
                    continue
                msg = d.get("message") or {}
                u, model = msg.get("usage"), (msg.get("model") or "")
                if not u or model in ("", "<synthetic>"):
                    continue
                mid = msg.get("id")
                if mid and mid in seen:
                    continue
                if mid:
                    seen.add(mid)
                g = lambda k: int(u.get(k) or 0)
                inp, cr, cc, out = (g("input_tokens"), g("cache_read_input_tokens"),
                                    g("cache_creation_input_tokens"), g("output_tokens"))
                if not any((inp, cr, cc, out)):
                    continue
                calls += 1
                pi, po = price(model, inp + cr + cc)
                # writes split by cache lifetime when the transcript records it
                split = u.get("cache_creation") or {}
                c1 = int(split.get("ephemeral_1h_input_tokens") or 0)
                c5 = cc - c1 if split else cc
                c = (inp * pi + cr * pi * cache_read_x(model) + c5 * pi * 1.25
                     + c1 * pi * 2.0 + out * po) / 1e6
                cost += c
                if pi >= PREMIUM_AT:
                    premium += c
                prompt += inp + cr + cc
                cache_read += cr
                end_ctx = inp + cr + cc + out
                window = 1_000_000 if any(b in model.lower() for b in BIG_CONTEXT) else 200_000
        if calls:
            sessions.append({"cost": cost, "prompt": prompt, "cache_read": cache_read,
                             "end_ctx": end_ctx, "window": window, "calls": calls,
                             "premium": premium})
    return sessions


def main():
    s = scan()
    if not s:
        print("\n  No Claude Code sessions found in the last 30 days on this machine.")
        print("  (Looked in ~/.claude/projects — nothing was read or sent.)\n")
        return
    spend = sum(x["cost"] for x in s)
    prompt = sum(x["prompt"] for x in s)
    cr = sum(x["cache_read"] for x in s)
    warm = (cr / prompt) if prompt else 0.0
    over = sum(1 for x in s if x["end_ctx"] / x["window"] >= OVERRUN_AT) / len(s)
    prem = (sum(x["premium"] for x in s) / spend) if spend else 0.0

    axes, room = [], 0
    if warm < CACHE_TARGET:
        gap = prompt * (CACHE_TARGET - warm) * 1.15 * 4.0 / 1e6
        axes.append(("cache warmth", f"{warm:.0%} (target 90%)", "ROOM", f"~${gap:,.0f}/mo"))
        room += 1
    else:
        axes.append(("cache warmth", f"{warm:.0%}", "none", "—"))
    if over > 0.10:
        axes.append(("sessions hitting the wall", f"{over:.0%} (target <10%)", "ROOM", "—"))
        room += 1
    else:
        axes.append(("sessions hitting the wall", f"{over:.0%}", "none", "—"))
    if prem > 0.60:
        axes.append(("premium-model share", f"{prem:.0%} of spend", "EXPOSURE", "—"))
        room += 1
    else:
        axes.append(("premium-model share", f"{prem:.0%} of spend", "none", "—"))

    verdict = ("QUALIFIED" if room >= 2 or warm < 0.75
               else ("MARGINAL" if room == 1 else "ALREADY EFFICIENT"))

    print(f"\n  CTO QUALIFIER  ·  {len(s)} sessions still on disk\n")
    print(f"  {'axis':<28}{'you':<22}{'verdict':<11}recoverable")
    for a, v, d, r in axes:
        print(f"  {a:<28}{v:<22}{d:<11}{r}")
    print(f"\n  estimated spend            ~${spend:,.0f} across those sessions")
    print(f"\n  {'':2}NOTE: Claude Code deletes transcripts after about 30 days, so this")
    print(f"  {'':2}is a recent SAMPLE, not your full history. If you have been using")
    print(f"  {'':2}Claude Code longer, your real totals are higher than the figure")
    print(f"  {'':2}above. The percentages are the part that matters here.")
    print(f"\n  VERDICT: {verdict}")
    if verdict == "ALREADY EFFICIENT":
        print("  You are running near the top of what this tool can improve.")
        print("  Honestly: you would get little from it. Not worth your time.")
    elif verdict == "MARGINAL":
        print("  One axis has room. Worth a look, not worth rearranging your week.")
    else:
        print("  There is real, measurable room here. You are a good test case.")

    print("\n  ── safe to paste back (no paths, prompts, or code) ──")
    print(f"  sessions={len(s)} spend=~${spend:,.0f} cache={warm:.0%} "
          f"overrun={over:.0%} premium={prem:.0%} verdict={verdict}")
    print("\n  Nothing was sent anywhere. This file makes no network calls;")
    print("  read it yourself: it is under 200 lines of stdlib Python.\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  qualifier failed: {e}")
    sys.exit(0)
