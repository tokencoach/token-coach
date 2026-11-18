#!/usr/bin/env python3
"""The proof readout's number is what everything is judged by, so it gets two
derivations that share no steps: the closed form, and simulations where the
true answer is known. Plus the rules that stop double counting.

  python3 tests/test_proof.py      exit 1 on any failure
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ops"))
import proof as P  # noqa: E402


def report(i, period, shown, held, holdout=True, tips=None):
    """shown and held are (adopted, decided)."""
    return {"install_id": i, "period": period, "holdout": holdout, "arms": [
        {"id": "ctx85", "arm": "fired", "tips": tips or shown[1], "decided": shown[1], "adopted": shown[0],
         "won": 0, "lost": 0, "flat": 0, "inconclusive": 0, "no_headroom": 0},
        {"id": "ctx85", "arm": "held", "tips": held[1], "decided": held[1], "adopted": held[0],
         "won": 0, "lost": 0, "flat": 0, "inconclusive": 0, "no_headroom": 0}]}


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    # the closed form, by hand: one install, 30/100 vs 10/100 is exactly +20 points
    one = P.stratified([(30, 100, 10, 100)])
    check("one install: 30/100 shown vs 10/100 held is +20 points", abs(one["value"] - 0.20) < 1e-9)
    check("and its interval excludes zero", one["low"] > 0)
    check("3/10 vs 2/10 is too close to call", (lambda r: r["low"] < 0 < r["high"])(P.stratified([(3, 10, 2, 10)])))
    check("an install missing an arm is skipped", P.stratified([(3, 10, 0, 0)]) is None)
    two = P.stratified([(1, 4, 0, 1), (10, 40, 2, 10)])
    check("a small install with 0 of 1 still has real uncertainty", two["high"] - two["low"] > 0.1)

    # within-install, not pooled: heavy actors in one arm must not fake an effect (Simpson's trap).
    # Install A acts a lot and mostly saw tips; install B rarely acts and mostly had them held.
    # In both, shown equals held, so the truth is 0; the raw pool says a large effect.
    strata = [(72, 90, 8, 10), (1, 10, 9, 90)]
    pooled = 73 / 100 - 17 / 100
    within = P.stratified(strata)["value"]
    check(f"Simpson's trap: raw pool says {pooled:+.0%}, within installs says {within:+.0%}",
          pooled > 0.5 and abs(within) < 0.01)

    # second derivation: simulate where the true effect is known
    rng = random.Random(20261101)

    def trial(effect, installs=120):
        strata = []
        for _ in range(installs):
            base = rng.uniform(0.05, 0.4)
            shown, held = rng.randint(4, 40), rng.randint(1, 10)
            k1 = sum(rng.random() < min(1, base + effect) for _ in range(shown))
            k0 = sum(rng.random() < base for _ in range(held))
            strata.append((k1, shown, k0, held))
        return P.stratified(strata)

    trials = [trial(0.15) for _ in range(300)]
    mean = sum(t["value"] for t in trials) / len(trials)
    cover = sum(t["low"] <= 0.15 <= t["high"] for t in trials) / len(trials)
    check(f"simulated true effect +15: mean estimate {mean:+.3f}", abs(mean - 0.15) < 0.01)
    check(f"95% intervals cover the truth {cover:.0%} of the time", 0.90 <= cover <= 0.99)
    nulls = [trial(0.0) for _ in range(300)]
    fp = sum(t["low"] > 0 or t["high"] < 0 for t in nulls) / len(nulls)
    check(f"no true effect: false alarms {fp:.1%} (about 5% expected)", fp <= 0.09)

    # counting rules
    a = report("a", "2026-W44", (10, 40), (1, 10))
    newer = report("a", "2026-W45", (20, 80), (2, 20))
    res = P.read([a, newer, report("b", "2026-W45", (5, 20), (1, 5))])
    check("only the newest report per install counts", res["shown"]["decided"] == 100 and res["installs"] == 2)
    res = P.read([report("c", "2026-W45", (5, 20), (1, 5), holdout=False)])
    check("an install with the holdout off drops out", res["installs"] == 0 and res["holdout_off"] == 1)
    res = P.read([report("d", "2026-W45", (5, 20), (1, 5), tips=99999)])
    check("an impossible number of tips is refused", res["installs"] == 0 and res["refused"] == 1)
    check("no reports at all still reads", P.read([])["primary"] is None)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
