#!/usr/bin/env python3
"""CTO savings receipt — the shareable word-of-mouth card.

Renders a small, on-brand SVG card carrying only a GRADED savings number (the
conservative low bound from the ROI ledger, never raw cache noise) plus the CTO
mark. Deterministic (reuses mark.svg), so it costs no model tokens and looks
identical every time. The user chooses to share it; nothing is transmitted.

Honesty: the figure comes from roi_ledger.summarize()'s ceiling-capped total, and
a receipt is only offered once graded savings clear a floor. A card that overstates
once ends the trust the product sells.

  receipt.py [--days N] [--theme dark|light] [--out FILE]   # render the card
  receipt.py --json [--days N]                              # {shareable, graded, wins, lo, hi}
  receipt.py --demo [--out FILE]                            # sample numbers, for preview only
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mark  # noqa: E402

MIN_SHARE_USD = 1.0   # below this, there is nothing worth bragging about yet


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def gather(days=30, demo=False):
    if demo:
        return {"graded": 6, "wins": 4, "lo": 1640.0, "hi": 2210.0, "demo": True}
    try:
        import roi_ledger
        recs = roi_ledger.load_ledger()
        if days:
            cutoff = time.time() - days * 86400
            recs = [r for r in recs if float(r.get("ts") or 0) >= cutoff]
        hist = roi_ledger.load_history()
        graded, wins, lo, hi = roi_ledger.summarize(recs, hist)
        return {"graded": graded, "wins": wins, "lo": float(lo), "hi": float(hi), "demo": False}
    except Exception:
        return {"graded": 0, "wins": 0, "lo": 0.0, "hi": 0.0, "demo": False}


def _money(v):
    v = int(round(v))
    return "$" + format(v, ",")


# theme tokens; the card is its own instrument, but respects light/dark
THEMES = {
    "dark":  {"bg": "#0c110f", "panel": "#141c18", "ink": "#e9efeb", "muted": "#8a968f",
              "signal": "#38d38f", "line": "#243029"},
    "light": {"bg": "#f3f6f4", "panel": "#ffffff", "ink": "#0e1512", "muted": "#4d5a54",
              "signal": "#0c8f59", "line": "#dbe3de"},
}


def card_svg(days=30, theme="dark", demo=False):
    d = gather(days, demo=demo)
    t = THEMES.get(theme, THEMES["dark"])
    # A demo exists to preview the LAYOUT, never a number. The earlier demo rendered
    # a plausible "$1,640 saved on my Claude bill" at 76px, marked only by an 11px
    # muted "EXAMPLE" in the corner. Crop that tag off a screenshot and it is a
    # fabricated savings claim travelling under our name, which is the one failure
    # this card exists to never commit. A placeholder cannot be mistaken for a claim.
    saved = "$X,XXX" if d.get("demo") else _money(d["lo"] if d["lo"] > 0 else 0)
    wins = d["wins"]
    period = f"last {days} days"
    winline = f"{wins} win{'' if wins == 1 else 's'} graded · {period}"
    # the dial reads "healthy" — the point of the card is a good state
    dial = mark.svg(64, pct=82.0).replace("<svg ", '<svg x="40" y="40" ', 1)
    W, H = 640, 336
    demo_tag = ('<text x="600" y="34" text-anchor="end" font-family="ui-monospace,monospace" '
                'font-size="11" fill="%s" letter-spacing="1.5">EXAMPLE</text>' % t["muted"]) if demo else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="-apple-system,Segoe UI,Roboto,sans-serif">
  <rect width="{W}" height="{H}" rx="20" fill="{t['bg']}"/>
  <rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="19.5" fill="none" stroke="{t['line']}"/>
  {dial}
  <text x="116" y="66" font-family="ui-monospace,monospace" font-size="22" font-weight="700" fill="{t['ink']}" letter-spacing="-0.5">CTO</text>
  <text x="116" y="86" font-family="ui-monospace,monospace" font-size="11" fill="{t['muted']}" letter-spacing="2">TOKEN COACH</text>
  {demo_tag}
  <text x="40" y="196" font-size="76" font-weight="800" fill="{t['signal']}" letter-spacing="-2">{_esc(saved)}</text>
  <text x="44" y="232" font-size="19" fill="{t['ink']}">saved on my Claude bill</text>
  <text x="40" y="272" font-family="ui-monospace,monospace" font-size="14" fill="{t['muted']}">{_esc(winline)}</text>
  <line x1="40" y1="292" x2="{W-40}" y2="292" stroke="{t['line']}"/>
  <text x="40" y="316" font-family="ui-monospace,monospace" font-size="12.5" fill="{t['muted']}">cut with CTO · runs local · never sees your chat</text>
</svg>"""


def main():
    args = sys.argv[1:]

    def opt(flag, default=None, cast=str):
        if flag in args:
            i = args.index(flag)
            if i + 1 < len(args):
                return cast(args[i + 1])
        return default

    days = opt("--days", 30, int)
    demo = "--demo" in args

    if "--json" in args:
        import json
        d = gather(days, demo=demo)
        d["shareable"] = d["wins"] > 0 and d["lo"] >= MIN_SHARE_USD
        print(json.dumps(d))
        return

    d = gather(days, demo=demo)
    if not demo and not (d["wins"] > 0 and d["lo"] >= MIN_SHARE_USD):
        sys.stderr.write(
            "No graded savings to put on a receipt yet. CTO renders one once it has "
            "verified wins in the ROI ledger (run it a while, or try --demo to preview).\n")
        sys.exit(1)

    body = card_svg(days=days, theme=opt("--theme", "dark"), demo=demo)
    out = opt("--out")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        print(f"wrote {out}")
    else:
        print(body)


if __name__ == "__main__":
    main()
