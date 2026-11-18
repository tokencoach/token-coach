#!/usr/bin/env python3
"""Regression-gate tests for the checks prove.py computes itself (coverage E1,
vetting), without running the whole suite.

  python3 tests/test_prove.py      exit 1 on any failure
"""
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ops"))
import prove as P  # noqa: E402


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    nodes = P.node_ids(P.ROOT)
    check("today's graph has no uncovered new node against itself", not P.coverage_problems(nodes))
    base = {k: v for k, v in nodes.items() if k != "vet-before-install"}
    check("a new node that names its coverage topic passes", not P.coverage_problems(base))
    base = {k: v for k, v in nodes.items() if k != "vague-ask"}
    check("a new node with no coverage topic fails",
          any("vague-ask: no coverage topic" in b for b in P.coverage_problems(base)))
    check("every third-party node has a current vetting record", not P.vetting_problems())
    check("a vetting record past 90 days fails",
          any("vetted" in b for b in P.vetting_problems(today=date(2027, 6, 1))))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
