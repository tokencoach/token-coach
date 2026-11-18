#!/usr/bin/env python3
"""token-coach statusline for Claude Code.

Claude Code pipes a JSON status object on stdin (model, transcript_path,
cost, workspace...). We print one line:

  <model> | ctx 41% (82k/200k) | cache warm 42m | 1.6x your usual

The cache segment counts down to when the prompt cache expires and, in the last
fifth of its lifetime or once cold, shows how much the next reply would re-read
("cache 4m left 310k to re-read"). It needs Claude Code 2.1.251 or later; on
older versions it shows the share of the last prompt read from cache.

("$0.87" instead, for someone paying per token: see units.py.)

Context is estimated from the last API call recorded in the session
transcript (input + cache read + cache creation + output). Never crashes:
on any error it degrades to whatever segments it could compute.

Install via /token-coach:settings statusline or set in ~/.claude/settings.json:
  "statusLine": {"type": "command", "command": "python3 /abs/path/statusline.py"}
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    # One source of truth for the context window, synced from prices.json.
    from usage_report import window_for
except Exception:
    def window_for(model, ctx=0):
        big = ("fable", "mythos", "opus-5", "opus-4-6", "opus-4-7", "opus-4-8",
               "sonnet-4-6", "sonnet-5", "haiku-5-5", "[1m]")
        w = 1_000_000 if any(b in (model or "").lower() for b in big) else 200_000
        return 1_000_000 if ctx > w else w

DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
# Direction A, "calm instrument" (docs/brand.md): sage when all is well, copper
# when something is worth a look, bold copper at the high end. Never red: an
# alarm colour on an always-visible bar raises the very worry CTO removes.
GREEN, YELLOW, RED = "\033[38;5;65m", "\033[38;5;173m", "\033[1;38;5;173m"
BAR_W = 8

# The mark, one monospace cell wide. Below 16px the SVG is not scaled down —
# it switches representation, and this is that representation. Fill carries the
# same reading as the dial's needle.
GLYPHS = ["○", "◔", "◑", "◕", "●"]


def glyph(pct):
    return GLYPHS[min(len(GLYPHS) - 1, int(max(0.0, min(100.0, pct)) / 100 * len(GLYPHS)))]


def show_glyph():
    """Opt-out: it costs a character of statusline width, which is the only
    budget that exists there."""
    if os.environ.get("CTO_NO_GLYPH"):
        return False
    try:
        with open(os.path.join(os.path.expanduser("~"), ".claude",
                              "token-coach", "config.json")) as f:
            return json.load(f).get("glyph", True) is not False
    except (OSError, ValueError):
        return True


def bar(pct, color):
    filled = max(0, min(BAR_W, round(pct / 100 * BAR_W)))
    return f"{color}{'█' * filled}{DIM}{'░' * (BAR_W - filled)}{RESET}"


def compact(n):
    return f"{n / 1e6:.1f}M" if n >= 1_000_000 else f"{n // 1000}k"


def last_usage(path):
    """Last main-thread assistant usage from the transcript tail (fast)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 262_144))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, ValueError):
        return None
    for line in reversed(lines):
        if '"usage"' not in line or '"assistant"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        u = msg.get("usage")
        model = msg.get("model") or ""
        # skip <synthetic> entries (local-command echoes) — they carry
        # all-zero usage and would read as "context reset to 0"
        if not u or model in ("", "<synthetic>"):
            continue
        if any(int(u.get(k) or 0) for k in
               ("input_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens", "output_tokens")):
            return model, u
    return None


def cache_timer(pc, now=None):
    """How long the prompt cache has left, from Claude Code's own `prompt_cache`
    object (2.1.251 or later). The cache going cold is the one cost a user can
    see coming and avoid: once it expires, the next reply re-reads the whole
    conversation at full price. Returns "" when the object is absent, so older
    versions keep the plain percentage."""
    if not isinstance(pc, dict) or not pc.get("caching_observed"):
        return ""
    import time
    now = time.time() if now is None else now
    cold = pc.get("recache_tokens_if_cold")
    size = f" {DIM}{compact(int(cold))} to re-read{RESET}" if isinstance(cold, (int, float)) and cold >= 20_000 else ""
    exp = pc.get("expires_at")
    left = (exp - now) if isinstance(exp, (int, float)) else None
    if not pc.get("warm") or left is None or left <= 0:
        return f"cache {YELLOW}cold{RESET}{size}" if size else f"cache {DIM}cold{RESET}"
    total = 3600 if pc.get("ttl") == "1h" else 300
    mins = left / 60
    span = f"{mins:.0f}m" if mins >= 1 else f"{left:.0f}s"
    if left <= 0.2 * total:           # the last fifth: worth a glance before stepping away
        return f"cache {YELLOW}{span} left{RESET}{size}"
    return f"cache {GREEN}warm{RESET} {DIM}{span}{RESET}"


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    mdl = data.get("model")
    model = (mdl.get("display_name") if isinstance(mdl, dict) else None) or "Claude"
    segs = [f"{BOLD}{model}{RESET}"]
    lead = ""

    tp = data.get("transcript_path") or ""
    found = last_usage(tp) if isinstance(tp, str) and tp else None
    if found and isinstance(found[1], dict):
        model_id, u = found

        def g(k):
            try:
                return max(0, int(float(u.get(k) or 0)))
            except (TypeError, ValueError):
                return 0
        ctx = (g("input_tokens") + g("cache_read_input_tokens")
               + g("cache_creation_input_tokens") + g("output_tokens"))
        window = window_for(model_id, ctx)
        pct = 100.0 * ctx / window
        color = GREEN if pct < 50 else (YELLOW if pct < 80 else RED)
        if show_glyph():
            # the needle's reading, in one cell, in the colour of the state
            lead = f"{color}{glyph(pct)}{RESET} "
        segs.append(f"{bar(pct, color)} {color}{pct:.0f}%{RESET} "
                    f"{DIM}{compact(ctx)}/{compact(window)}{RESET}")
        prompt = ctx - g("output_tokens")
        timer = cache_timer(data.get("prompt_cache"))
        if timer:
            segs.append(timer)
        elif prompt > 0:
            warm = 100.0 * g("cache_read_input_tokens") / prompt
            wcolor = GREEN if warm >= 70 else (YELLOW if warm >= 40 else RED)
            segs.append(f"cache {wcolor}{warm:.0f}%{RESET}")

    cst = data.get("cost")
    cost = cst.get("total_cost_usd") if isinstance(cst, dict) else None
    if isinstance(cost, (int, float)) and cost >= 0:
        # Dollars only for someone who pays per token. On a plan, this figure is
        # API-equivalent size, not a bill, so it reads against their usual session.
        try:
            import units
            if units.pays_per_token():
                segs.append(f"${cost:.2f}")
            else:
                rel = units.relative(cost)
                if rel:
                    segs.append(f"{DIM}{rel.replace(' session', '')}{RESET}")
        except Exception:
            pass

    print(lead + f" {DIM}|{RESET} ".join(segs))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Claude")                  # a status bar must never show a traceback
