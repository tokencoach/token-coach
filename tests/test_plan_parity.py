#!/usr/bin/env python3
"""The web plan check (site/plan-check.js) and the plugin's plan check
(scripts/plan_advisor.py) must give the same answer, word for word, on the same
numbers, including the exact halves where JavaScript and Python round apart.

  python3 tests/test_plan_parity.py      exit 1 on any failure (skips without node)
"""
import itertools
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import plan_advisor as P  # noqa: E402
import plan_card as C  # noqa: E402


def main():
    if not shutil.which("node"):
        print("skip: node is not installed (CI runs this)")
        return 0
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    monthly = [0, 7, 9.5, 10, 12.5, 25, 40, 49.99, 50, 99, 100, 125, 150, 199.5, 200, 250, 399, 400, 401,
               713, 1000, 2400, 12345.67]
    burst = [0, 2.5, 18, 180, 999.5]
    pays = [None, 17, 20, 50, 100, 120, 200, 250]
    cases = [(m, b, p, False) for m, b, p in itertools.product(monthly, burst, pays)]
    cases += [(m, b, None, True) for m, b in itertools.product(monthly, burst)]
    url = "file://" + os.path.join(ROOT, "site", "plan-check.js").replace(" ", "%20")
    code = ("import {decide, cardLines, PLANS, PRICES_CHECKED} from " + json.dumps(url) + ";"
            "let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>{"
            "const cs=JSON.parse(s);"
            "process.stdout.write(JSON.stringify({plans:PLANS,checked:PRICES_CHECKED,"
            "out:cs.map(c=>decide(c[0],c[1],c[2],c[3])),"
            "cards:cs.filter(c=>c[3]||c[2]).map(c=>cardLines(c[0],c[1],c[2],c[3],decide(c[0],c[1],c[2],c[3])[0]))}))});")
    r = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(cases),
                       capture_output=True, text=True)
    check("node ran the module", r.returncode == 0)
    if r.returncode:
        print(r.stderr[-800:])
    else:
        js = json.loads(r.stdout)
        check("same plans and prices", [list(x) for x in P.PLANS] == js["plans"])
        check("same price-check date", P.PRICES_CHECKED == js["checked"])
        diffs = [(c, list(P.decide(*c)), j) for c, j in zip(cases, js["out"]) if list(P.decide(*c)) != j]
        for c, py, j in diffs[:3]:
            print("  differs on", c, "\n    py:", py, "\n    js:", j)
        check(f"{len(cases)} cases give the same verdict, reason and action", not diffs)
        cardcases = [c for c in cases if c[3] or c[2]]
        py_cards = [C.card_lines(m, b, p, a, P.decide(m, b, p, a)[0]) for m, b, p, a in cardcases]
        js_cards = [dict(j, foot=j["foot"].replace("in my browser", "on my machine")) for j in js["cards"]]
        cdiff = [(c, x, y) for c, x, y in zip(cardcases, py_cards, js_cards) if x != y]
        for c, x, y in cdiff[:2]:
            print("  card differs on", c, "\n    py:", x, "\n    js:", y)
        check(f"{len(cardcases)} share cards carry the same words", not cdiff)
        verdicts = {tuple(P.decide(*c))[0] for c in cases}
        check(f"every verdict is exercised ({len(verdicts)})", len(verdicts) >= 7)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
