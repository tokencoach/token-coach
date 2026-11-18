#!/usr/bin/env python3
"""The plan check as a card worth posting: the verdict and two numbers, nothing else.

Same words as the web plan check (site/plan-check.js cardLines; the parity test
keeps them identical), drawn as a 1200x630 card, the size every social site
previews well. Written to ~/.claude/token-coach/cards/ as an SVG and as a page
that saves it as a PNG in the browser. Nothing is uploaded; the user decides
whether to post it. No project names, paths or prompts can appear on it: the
only inputs are the verdict, the monthly figure, the busiest window and the plan.

  plan_card.py [--pay N | --api | --from-text "..."] [--days 30] [--json]
"""
import json
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plan_advisor as P  # noqa: E402

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CALM = ("keep", "stay", "looks right")


def _money(v):
    return "$" + format(float(format(v, ".0f")), ",.0f")


def card_lines(monthly, burst, pay, on_api, rec):
    """The card's words. Mirrors cardLines() in site/plan-check.js."""
    plan = next((n for n, p in P.PLANS if p == pay), None)
    if on_api:
        big = f"{_money(monthly)}/mo at API rates"
    else:
        mult = format(monthly / pay, ".1f")
        mult = mult[:-2] if mult.endswith(".0") else mult
        big = f"{mult}x the value of my {plan or _money(pay)} plan"
    return {"eyebrow": "MY CLAUDE PLAN CHECK", "verdict": rec,
            "calm": any(w in rec.lower() for w in CALM), "big": big,
            "small": f"Busiest 5-hour window: {_money(burst)} at API prices",
            "foot": "tokencoach.dev/plan-check  ·  computed on my machine"}


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(L):
    tone = "#38d38f" if L["calm"] else "#E8A15C"
    sans = "-apple-system,Segoe UI,Roboto,sans-serif"
    mono = "ui-monospace,Menlo,monospace"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630">
  <rect width="1200" height="630" fill="#0c110f"/>
  <rect x="1" y="1" width="1198" height="628" fill="none" stroke="#243029" stroke-width="2"/>
  <path d="M83.1 136.9 A38 38 0 1 1 136.9 136.9" fill="none" stroke="#243029" stroke-width="9" stroke-linecap="round"/>
  <path d="M83.1 136.9 A38 38 0 1 1 145.4 96.6" fill="none" stroke="#38d38f" stroke-width="9" stroke-linecap="round"/>
  <text x="170" y="112" font-family="{mono}" font-size="34" font-weight="700" fill="#e9efeb">CTO</text>
  <text x="172" y="140" font-family="{mono}" font-size="16" fill="#8a968f">TOKEN COACH</text>
  <text x="72" y="244" font-family="{mono}" font-size="20" font-weight="600" fill="#8a968f">{_esc(L['eyebrow'])}</text>
  <text x="68" y="326" font-family="{sans}" font-size="72" font-weight="700" fill="{tone}">{_esc(L['verdict'])}</text>
  <text x="70" y="404" font-family="{sans}" font-size="44" font-weight="600" fill="#e9efeb">{_esc(L['big'])}</text>
  <text x="72" y="456" font-family="{sans}" font-size="26" fill="#8a968f">{_esc(L['small'])}</text>
  <line x1="72" y1="536" x2="1128" y2="536" stroke="#243029" stroke-width="2"/>
  <text x="72" y="578" font-family="{mono}" font-size="20" fill="#8a968f">{_esc(L['foot'])}</text>
</svg>"""


def page(svg_text):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>My Claude plan check</title>
<style>body{{margin:0;padding:24px;background:#111615;color:#e5ebe8;font:16px -apple-system,Segoe UI,sans-serif}}
main{{max-width:900px;margin:0 auto}}svg{{width:100%;height:auto;border-radius:12px}}
button{{margin-top:14px;padding:12px 20px;border-radius:999px;border:0;background:#E08A55;color:#111615;font-weight:600;cursor:pointer}}
p{{color:#9AA8A3;font-size:.9rem}}</style></head><body><main>
{svg_text}
<button id="save">Save as PNG</button>
<p>Made on your machine by CTO. Nothing here was uploaded. If the button does nothing in this browser, take a screenshot of the card.</p>
</main><script>
document.getElementById("save").onclick = function () {{
  var s = new XMLSerializer().serializeToString(document.querySelector("svg"));
  var img = new Image();
  img.onload = function () {{
    var c = document.createElement("canvas"); c.width = 1200; c.height = 630;
    c.getContext("2d").drawImage(img, 0, 0);
    c.toBlob(function (b) {{ var a = document.createElement("a"); a.href = URL.createObjectURL(b);
      a.download = "claude-plan-check.png"; a.click(); }}, "image/png");
  }};
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(s);
}};
</script></body></html>
"""


def main():
    args = sys.argv[1:]
    days = int(args[args.index("--days") + 1]) if "--days" in args else 30
    pay, on_api = None, "--api" in args
    if "--pay" in args:
        try:
            pay = float(args[args.index("--pay") + 1])
        except (IndexError, ValueError):
            pay = None
    if "--from-text" in args:
        text = " ".join(args[args.index("--from-text") + 1:]).lower()
        if "api" in text.split() or "per token" in text:
            on_api = True
        elif pay is None:
            for name, price in P.PLANS:
                if name.lower() in text.split() and price:
                    pay = price
            nums = [w.strip("$") for w in text.split() if w.strip("$").replace(".", "", 1).isdigit()]
            if nums and pay is None:
                pay = float(nums[0])
    if not on_api and not (pay and pay > 0):
        print("plan card: say what you pay first, for example `/token-coach:plan share 100` or `share api`.")
        return 1
    a = P.assess(days, pay, on_api)
    if a.get("status") != "ok":
        print(f"plan card: {a.get('detail')}")
        return 1
    L = card_lines(a["monthly"], a["burst"], pay, on_api, a["recommendation"])
    if "--json" in args:
        print(json.dumps(L, indent=1))
        return 0
    out = os.path.join(BASE, "cards")
    os.makedirs(out, mode=0o700, exist_ok=True)
    stem = os.path.join(out, f"plan-{date.today().isoformat()}")
    s = svg(L)
    with open(stem + ".svg", "w") as f:
        f.write(s)
    with open(stem + ".html", "w") as f:
        f.write(page(s))
    print(f"card: {stem}.html (open it to save a PNG); the SVG is beside it.")
    print(f"it reads: {L['verdict']}. {L['big']}. {L['small']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
