#!/usr/bin/env python3
"""CTO job plan: the cheapest sound way to run one request shape many times.

Classification, extraction, tagging, summarising a backlog, grading: any job
that sends the same instructions with a different item each time. Three levers
decide its cost, and they multiply:

  the model      the cheapest one that passes your own check, not the cheapest
  the shared part  instructions and examples repeated in every request can be
                 cached: read at a fraction of the input price after the first
  waiting        if nobody needs the answer now, the Message Batches API
                 charges half price

The arithmetic is exact and uses the same price table as the rest of CTO. What
it cannot know is quality: whether a cheaper model is good enough for your
items. So the plan always ends with the check to run before switching.

Works for any caller of the Claude API, in any tool. Nothing is read from your
machine and nothing is sent.

  job_plan.py --items N --shared T --item T --output T [--wait] [--now MODEL] [--models a,b] [--json]
  job_plan.py --preset NAME [--items N] [...]   start from a typical job shape
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usage_report as U  # noqa: E402

MIN_CACHE = 1024         # shortest shared part worth caching on any model
BATCH_SRC = "https://platform.claude.com/docs/en/build-with-claude/batch-processing"
CACHE_SRC = "https://platform.claude.com/docs/en/build-with-claude/prompt-caching"
# Typical shapes of repeated jobs, in tokens: (shared, item, output, what).
# Starting points only, not measurements: replace them with one real item
# counted by the free token counting endpoint before you trust the total.
PRESETS = {
    "classify":  (1500, 300, 10, "label each item with one of a fixed set of categories (tickets, reviews, leads)"),
    "extract":   (1200, 1500, 200, "pull fields from a document into JSON (invoices, forms, resumes)"),
    "summarize": (600, 4000, 250, "summarise a long item (call transcripts, email threads, articles)"),
    "translate": (500, 800, 900, "translate a short text (product pages, UI strings, support macros)"),
    "reply":     (3000, 400, 250, "draft a reply from a policy or knowledge base (support, sales)"),
    "write":     (1000, 200, 150, "write short copy per item (product descriptions, captions, subject lines)"),
    "grade":     (2000, 1500, 150, "grade an answer against a rubric (evals, homework, QA review)"),
}
DEFAULT_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]


def options(model, items, shared, item, output, wait):
    """Every way to run the job on one model -> [{mode, usd, note}], cheapest first."""
    i, o, known = U.price_at(model, shared + item)
    rx = U.cache_read_x(model)
    plain = items * ((shared + item) * i + output * o) / 1e6
    out = [{"mode": "one at a time", "usd": plain}]
    cacheable = shared >= MIN_CACHE and items > 1
    if cacheable:
        cached = (shared * i * U.CACHE_5M_X + (items - 1) * shared * i * rx
                  + items * (item * i + output * o)) / 1e6
        out.append({"mode": "one at a time, shared part cached", "usd": cached})
    if wait:
        out.append({"mode": "batch", "usd": plain * U.BATCH_X})
        if cacheable:
            best = (shared * i * U.CACHE_1H_X + (items - 1) * shared * i * rx
                    + items * (item * i + output * o)) / 1e6 * U.BATCH_X
            out.append({"mode": "batch, shared part cached", "usd": best, "best_case": True})
    out.sort(key=lambda x: x["usd"])
    for x in out:
        x["model"], x["known"] = model, known
    return out


def plan(items, shared, item, output, wait=False, now=None, models=None):
    items, shared, item, output = (max(0, int(x)) for x in (items, shared, item, output))
    items = max(1, items)
    names = [m for m in (models or DEFAULT_MODELS) if m][:8]
    rows = []
    for m in names:
        opts = options(m, items, shared, item, output, wait)
        sure = [x for x in opts if not x.get("best_case")]
        rows.append({"model": m, "known": opts[0]["known"], "pick": sure[0], "options": opts,
                     "best_case": next((x for x in opts if x.get("best_case")), None)})
    rows.sort(key=lambda r: r["pick"]["usd"])
    base = None
    if now:
        i, o, known = U.price_at(now, shared + item)
        base = {"model": now, "known": known, "usd": items * ((shared + item) * i + output * o) / 1e6}
    return {"items": items, "shared": shared, "item": item, "output": output, "wait": bool(wait),
            "rows": rows, "now": base, "cacheable": shared >= MIN_CACHE and items > 1,
            "verified": getattr(U, "PRICES_VERIFIED", None)}


def money(x):
    return f"${x:,.2f}" if x >= 1 else f"${x:.4f}"


def render(p):
    L = [f"CTO job plan: {p['items']:,} requests, each {p['shared']:,} shared + {p['item']:,} item "
         f"tokens in and {p['output']:,} out, at list prices."]
    if p["now"]:
        L.append(f"As you run it now ({p['now']['model']}, one at a time, nothing cached): {money(p['now']['usd'])}.")
    L.append("")
    L.append("Cheapest sure way on each model:")
    for r in p["rows"]:
        k = r["pick"]
        line = f"- {r['model']}: {money(k['usd'])} ({k['mode']})"
        if p["now"] and p["now"]["usd"] > 0:
            line += f", {100 * (1 - k['usd'] / p['now']['usd']):.0f}% less than now"
        if r["best_case"]:
            line += f"; as low as {money(r['best_case']['usd'])} if the batch also hits the cache"
        if not r["known"]:
            line += " (unknown model, priced as a mid-tier default)"
        L.append(line)
    L.append("")
    if p["wait"]:
        L.append("Batch: half price on everything, most batches finish within an hour, the limit is 24 hours. "
                 "Cache hits inside a batch are not guaranteed, so the batch price is the sure one.")
    else:
        L.append("If nobody is waiting for the answers, say so: the Message Batches API runs the same job at half price.")
    if p["cacheable"]:
        L.append("Caching: put the shared part first and keep it identical in every request, and let the first "
                 "request finish before sending the rest: requests sent before it completes are billed in full.")
    elif p["items"] > 1:
        L.append(f"Caching: the shared part is under {MIN_CACHE:,} tokens, too short to cache. Nothing to gain there.")
    L.append("Before moving to a cheaper model: run 50 to 100 items you have already labelled on both models and "
             "compare. A cheaper model only saves money if it passes that check.")
    L.append("For labels or fields, ask for structured output so a malformed reply never costs a retry.")
    return "\n".join(L)


def main():
    a = sys.argv[1:]

    def num(flag, default=0):
        try:
            return int(float(a[a.index(flag) + 1])) if flag in a else default
        except (IndexError, ValueError):
            return default

    def text(flag):
        try:
            return a[a.index(flag) + 1] if flag in a else None
        except IndexError:
            return None

    preset = text("--preset")
    if preset is not None and preset not in PRESETS:
        print(f"Unknown preset {preset!r}. Choose one of: {', '.join(PRESETS)}")
        return 2
    if preset:
        sh, it, out, what = PRESETS[preset]
        p = plan(num("--items", 10000), num("--shared", sh), num("--item", it), num("--output", out),
                 wait="--wait" in a, now=text("--now"),
                 models=[m.strip() for m in (text("--models") or "").split(",") if m.strip()] or None)
        if "--json" in a:
            p["preset"] = {"name": preset, "what": what, "note": "typical shape, not a measurement"}
            print(json.dumps(p, indent=1))
        else:
            print(f"  Preset '{preset}': {what}.")
            print("  Typical sizes, not yours: count one real item with the free token counter, then pass --shared, --item and --output.\n")
            print(render(p))
        return 0
    if "--items" not in a:
        print(__doc__.strip().splitlines()[-3].strip())
        print("Presets: " + ", ".join(PRESETS))
        print("Example: job_plan.py --items 20000 --shared 1800 --item 350 --output 40 --wait --now claude-opus-5-5")
        return 2
    models = [m.strip() for m in (text("--models") or "").split(",") if m.strip()] or None
    p = plan(num("--items", 1), num("--shared"), num("--item"), num("--output"),
             wait="--wait" in a, now=text("--now"), models=models)
    print(json.dumps(p, indent=1) if "--json" in a else render(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
