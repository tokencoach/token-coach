#!/usr/bin/env python3
"""CTO mark — a gauge that is also a C.

The idea the whole identity hangs on: a three-quarter dial and the letter C are
the same shape. So the logo is not a picture of the product, it IS the product's
instrument — and because the needle takes an angle, the same mark can sit still
as a logo or move as a live readout.

Constraints it was drawn against:
  * legible at 16px (browser tab) — so: one closed form, one needle, no detail
  * monochrome-safe — colour carries state, never meaning
  * degrades to a single character in a terminal, where SVG cannot go

Usage:
  mark.py svg [--size N] [--pct P] [--mono] [--out FILE]
  mark.py glyph --pct P        # terminal fallback
  mark.py sheet --out FILE     # all variants, one page
"""
import math
import sys

# The gap is centred due east and spans 100 degrees, so the drawn arc runs from
# +50 round through the top, left and bottom to +310. Opening east is what makes
# it a C and not a backwards C — get this wrong and the whole idea collapses.
ARC_A, ARC_B, R = 50.0, 310.0, 8.0
CX = CY = 12.0

# Fill characters for the terminal: the same "how full is it" reading as the
# needle, in one monospace cell.
GLYPHS = ["○", "◔", "◑", "◕", "●"]


def polar(deg, r=R):
    a = math.radians(deg)
    return CX + r * math.cos(a), CY - r * math.sin(a)


def arc_path(r=R):
    """From upper-right, counterclockwise over the top and round to lower-right."""
    x1, y1 = polar(ARC_A, r)
    x2, y2 = polar(ARC_B, r)
    return f"M{x1:.2f} {y1:.2f}A{r} {r} 0 1 0 {x2:.2f} {y2:.2f}"


def needle_deg(pct):
    """0% rests at the lower gap edge and travels the drawn arc to 100% at the
    upper edge, so the needle never crosses the opening."""
    return ARC_B - (ARC_B - ARC_A) * pct / 100.0


def svg(size=24, pct=32.0, mono=False, ring_only=False):
    """pct 0-100 places the needle along the dial."""
    pct = max(0.0, min(100.0, pct))
    nx, ny = polar(needle_deg(pct), R - 2.6)
    # colour encodes state; the form never changes
    if mono:
        dial = needle = "currentColor"
    else:
        needle = "#2c6b59" if pct < 50 else ("#8f6d18" if pct < 80 else "#9c3a29")
        dial = "#a2542c"
    # heavier strokes at small sizes or the form disappears
    dial_w = 2.6 if size >= 24 else 3.0
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size}" height="{size}" fill="none" stroke-linecap="round">'
        f'<path d="{arc_path()}" stroke="{dial}" stroke-width="{dial_w}"/>'
        + ("" if ring_only else
           f'<path d="M{CX} {CY}L{nx:.2f} {ny:.2f}" stroke="{needle}" stroke-width="2.2"/>'
           f'<circle cx="{CX}" cy="{CY}" r="1.7" fill="{needle}" stroke="none"/>')
        + "</svg>")


def glyph(pct):
    return GLYPHS[min(len(GLYPHS) - 1, int(max(0.0, min(100.0, pct)) / 100 * len(GLYPHS)))]


def sheet():
    def row(label, cells):
        return (f'<tr><th>{label}</th>'
                + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    sizes = [16, 24, 32, 64]
    states = [(18, "quiet"), (45, "working"), (72, "watch"), (93, "act now")]
    return f"""<title>CTO — the mark</title>
<style>
:root{{--bg:#e8ecf0;--card:#f8fafb;--ink:#12181f;--mid:#4e5b68;--faint:#8a96a2;--rule:#c9d3db;
--cop:#a2542c;--mono:ui-monospace,"SF Mono",Menlo,monospace;
--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0d1218;--card:#141b23;--ink:#e0e7ee;--mid:#98a5b2;
--faint:#6b7784;--rule:#242f3a;--cop:#dc8b5c}}}}
:root[data-theme="dark"]{{--bg:#0d1218;--card:#141b23;--ink:#e0e7ee;--mid:#98a5b2;--faint:#6b7784;
--rule:#242f3a;--cop:#dc8b5c}}
:root[data-theme="light"]{{--bg:#e8ecf0;--card:#f8fafb;--ink:#12181f;--mid:#4e5b68;--faint:#8a96a2;
--rule:#c9d3db;--cop:#a2542c}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);line-height:1.55}}
.w{{max-width:820px;margin:0 auto;padding:clamp(1.4rem,1rem+2vw,3rem) 1.2rem 4rem;
display:flex;flex-direction:column;gap:2.2rem}}
.eye{{font-family:var(--mono);font-size:.66rem;letter-spacing:.2em;text-transform:uppercase;color:var(--cop)}}
h1{{font-family:var(--mono);font-size:clamp(1.4rem,1rem+2.5vw,2.2rem);margin:0;letter-spacing:-.02em}}
p{{margin:0;color:var(--mid);max-width:62ch}}
h2{{font-family:var(--mono);font-size:.68rem;letter-spacing:.18em;text-transform:uppercase;
color:var(--mid);margin:0 0 .9rem;padding-bottom:.5rem;border-bottom:1px solid var(--rule)}}
section{{display:flex;flex-direction:column}}
table{{border-collapse:collapse;width:100%}}
th,td{{padding:.7rem .6rem;text-align:left;border-bottom:1px solid var(--rule);vertical-align:middle}}
th{{font-family:var(--mono);font-size:.62rem;letter-spacing:.12em;text-transform:uppercase;
color:var(--faint);font-weight:600;white-space:nowrap}}
tbody tr:last-child td,tbody tr:last-child th{{border-bottom:0}}
.hero{{display:flex;align-items:center;gap:1.6rem;background:var(--card);border:1px solid var(--rule);
border-radius:4px;padding:1.6rem}}
.hero div{{display:flex;flex-direction:column;gap:.3rem}}
.hero b{{font-family:var(--mono);font-size:1.1rem}}
.hero span{{font-size:.85rem;color:var(--mid)}}
.cap{{font-family:var(--mono);font-size:.62rem;color:var(--faint);display:block;margin-top:.3rem}}
.term{{font-family:var(--mono);background:var(--card);border:1px solid var(--rule);border-radius:3px;
padding:.9rem 1.1rem;font-size:.86rem;overflow-x:auto;white-space:nowrap}}
.term i{{font-style:normal;color:var(--faint)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1px;
background:var(--rule);border:1px solid var(--rule);border-radius:4px;overflow:hidden}}
.cell{{background:var(--card);padding:.95rem 1.05rem}}
.cell b{{font-family:var(--mono);font-size:.78rem;display:block;margin-bottom:.25rem}}
.cell p{{font-size:.83rem}}
.mono-row{{display:flex;gap:1.2rem;align-items:center;flex-wrap:wrap}}
.chip{{display:flex;align-items:center;gap:.5rem;background:var(--card);border:1px solid var(--rule);
border-radius:3px;padding:.5rem .7rem;font-family:var(--mono);font-size:.78rem}}
.dark-demo{{background:#0d1218;color:#e0e7ee}}
.light-demo{{background:#e8ecf0;color:#12181f}}
</style>
<div class="w">
<header style="display:flex;flex-direction:column;gap:.7rem">
<div class="eye">CTO &middot; identity</div>
<h1>The mark</h1>
<p>A three-quarter dial and the letter C are the same shape. So the mark is not a picture of the
product &mdash; it is the instrument the product is. Because the needle takes an angle, the same
form sits still as a logo or moves as a live readout.</p>
</header>

<div class="hero">
  {svg(88)}
  <div><b>CTO</b><span>Token Coach</span>
  <span class="cap">dial open to the right &middot; needle at 32%</span></div>
</div>

<section><h2>Scale &mdash; it has to survive a browser tab</h2>
<table><tbody>
{row("colour", [svg(s) + f'<span class="cap">{s}px</span>' for s in sizes])}
{row("mono", [svg(s, mono=True) + f'<span class="cap">{s}px</span>' for s in sizes])}
</tbody></table>
<p style="margin-top:.9rem;font-size:.85rem">Stroke weight increases below 24px on purpose. A dial
drawn at one weight for all sizes vanishes into grey mush in a favicon.</p>
</section>

<section><h2>State &mdash; the needle is the readout</h2>
<table><tbody>
{row("dial", [svg(40, pct=p) + f'<span class="cap">{p}% &middot; {n}</span>' for p, n in states])}
{row("glyph", [f'<span style="font-size:1.4rem">{glyph(p)}</span>'
               + f'<span class="cap">{glyph(p)}</span>' for p, _ in states])}
</tbody></table>
<p style="margin-top:.9rem;font-size:.85rem">Colour carries state; the form never changes. In
monochrome the needle angle still reads, which is the point of choosing angle over fill.</p>
</section>

<section><h2>Terminal &mdash; where SVG cannot go</h2>
<div class="term dark-demo">{glyph(18)} CTO <i>&middot;</i> ███░░░░░ 38% <i>403k/1.0M</i> <i>&middot;</i> cache 97% <i>&middot;</i> $21.40</div>
<div class="term light-demo" style="margin-top:.5rem">{glyph(93)} CTO <i>&middot;</i> ███████░ 93% <i>929k/1.0M</i> <i>&middot;</i> cache 44% <i>&middot;</i> $58.10</div>
<p style="margin-top:.9rem;font-size:.85rem">One monospace cell, the same fill reading as the dial.
It costs a single character of statusline width, which is the only budget that exists there.</p>
</section>

<section><h2>Rules</h2>
<div class="grid">
<div class="cell"><b>Never redraw it</b><p>The dial is generated from one function. Hand-edited
copies drift; a generated mark cannot.</p></div>
<div class="cell"><b>Colour is state, not decoration</b><p>Copper dial, needle green/brass/red by
level. Never recolour the dial to match a background.</p></div>
<div class="cell"><b>Clear space</b><p>Half the mark's height on all sides. The open right side is
part of the form &mdash; do not close it or set type inside it.</p></div>
<div class="cell"><b>Below 16px, use the glyph</b><p>Do not scale the SVG smaller. Switch
representation instead.</p></div>
</div>
</section>
</div>"""


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "svg"

    def opt(flag, default=None, cast=str):
        if flag in args:
            i = args.index(flag)
            if i + 1 < len(args):
                return cast(args[i + 1])
        return default

    out = opt("--out")
    if cmd == "glyph":
        print(glyph(opt("--pct", 30.0, float)))
        return
    body = (sheet() if cmd == "sheet"
            else svg(opt("--size", 24, int), opt("--pct", 32.0, float), "--mono" in args))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        print(f"wrote {out}")
    else:
        print(body)


if __name__ == "__main__":
    main()
