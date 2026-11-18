#!/usr/bin/env python3
"""Mining brief tests (plan B4): counts and fixed pattern names only, so a
brief can leave the Mac without carrying a word of anyone's prompts.

  python3 tests/test_brief.py      exit 1 on any failure
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ops"))
import brief as B  # noqa: E402

OK = {"date": "2026-10-31", "window_days": 7, "entries_scanned": 10,
      "signals": [{"pattern": "compounding-context", "count": 3}]}


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    check("a counts-only brief passes", not B.problems(OK))
    check("prompt text in a signal is refused",
          B.problems(dict(OK, signals=[{"pattern": "compounding-context", "count": 3,
                                        "brief": "user asked to refactor billing.py"}])))
    check("an unknown pattern name is refused",
          B.problems(dict(OK, signals=[{"pattern": "my-secret-project", "count": 1}])))
    check("an extra top-level key is refused", B.problems(dict(OK, projects=["acme"])))
    check("a count that is not a whole number is refused",
          B.problems(dict(OK, signals=[{"pattern": "compounding-context", "count": "lots"}])))
    built = B.build(7)
    check("a freshly built brief passes its own allowlist", not B.problems(built))

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
