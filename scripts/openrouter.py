#!/usr/bin/env python3
"""Prices for models reached through OpenRouter, from OpenRouter's public list.

Claude Code can run against OpenRouter (ANTHROPIC_BASE_URL=https://openrouter.ai/api).
Its transcripts then carry OpenRouter model ids: "anthropic/claude-opus-5.5",
"openai/gpt-5.1", "deepseek/deepseek-v3.2". Anthropic ids are priced from CTO's
own table (dots normalised in usage_report.price_for); everything else is
priced from OpenRouter's public model list, cached here for a day.

What a refresh sends: one plain GET to https://openrouter.ai/api/v1/models, no
key, nothing about you or your usage. It runs only when this machine actually
uses OpenRouter (a "vendor/model" id in your history, or ANTHROPIC_BASE_URL
pointing at OpenRouter), and never when technique updates are off
(`/token-coach:settings sync off` or TOKEN_COACH_OFFLINE=1).

  openrouter.py refresh [--force]   fetch the price list if older than a day
  openrouter.py price <model-id>    show what CTO would charge for a model
"""
import json
import os
import sys
import time
import urllib.request

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CACHE = os.path.join(BASE, "openrouter_prices.json")
URL = "https://openrouter.ai/api/v1/models"
MAX_AGE = 86400
_mem = None


def _load():
    global _mem
    if _mem is None:
        try:
            with open(CACHE, encoding="utf-8") as f:
                _mem = json.load(f)
        except (OSError, ValueError):
            _mem = {}
    return _mem


def _per_m(v):
    try:
        x = float(v) * 1e6
        return x if x >= 0 else None
    except (TypeError, ValueError):
        return None


def lookup(model):
    """-> (input $/M, output $/M, cache-read multiplier or None) or None if unknown.
    Cache only: never touches the network."""
    m = (model or "").strip().lower()
    if "/" not in m:
        return None
    models = _load().get("models") or {}
    row = models.get(m) or models.get(m.split(":")[0])
    if not row:
        return None
    i, o, cr = row
    return i, o, (cr / i if (cr is not None and i) else None)


def uses_openrouter():
    if "openrouter.ai" in (os.environ.get("ANTHROPIC_BASE_URL") or ""):
        return True
    try:
        with open(os.path.join(BASE, "history.jsonl"), encoding="utf-8", errors="replace") as f:
            for line in f.readlines()[-400:]:
                try:
                    if any("/" in k for k in (json.loads(line).get("models") or {})):
                        return True
                except ValueError:
                    continue
    except OSError:
        pass
    return False


def _sync_off():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import corpus
        return corpus.offline()
    except Exception:
        return bool(os.environ.get("TOKEN_COACH_OFFLINE"))


def refresh(force=False, timeout=4.0):
    """-> short status string. Never raises."""
    global _mem
    if _sync_off():
        return "off (technique updates are off)"
    if not force and not uses_openrouter():
        return "skipped (OpenRouter not in use here)"
    age = time.time() - float(_load().get("fetched") or 0)
    if not force and age < MAX_AGE:
        return "fresh"
    try:
        req = urllib.request.Request(URL, headers={"Accept": "application/json", "User-Agent": "cto-plugin (+https://tokencoach.dev)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read(8_000_000).decode())
        models = {}
        for d in data.get("data") or []:
            p = d.get("pricing") or {}
            i, o = _per_m(p.get("prompt")), _per_m(p.get("completion"))
            if d.get("id") and i is not None and o is not None:
                models[d["id"].lower()] = [round(i, 6), round(o, 6), _per_m(p.get("input_cache_read"))]
        if not models:
            return "rejected (empty list)"
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        tmp = CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"fetched": time.time(), "source": URL, "models": models}, f)
        os.replace(tmp, CACHE)
        try:
            os.chmod(CACHE, 0o600)
        except OSError:
            pass
        _mem = None
        return f"updated ({len(models)} models)"
    except Exception as e:
        return f"unreachable ({e.__class__.__name__})"


def main():
    args = sys.argv[1:]
    if args[:1] == ["refresh"]:
        print(refresh(force="--force" in args))
    elif args[:1] == ["price"] and len(args) > 1:
        r = lookup(args[1])
        print(f"{args[1]}: " + (f"${r[0]:g} in / ${r[1]:g} out per million"
                                + (f", cache reads {r[2]:.2f}x" if r[2] else "") if r else "not in the cached list"))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
