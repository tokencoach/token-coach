#!/usr/bin/env python3
"""Runner health tests (plan B5): the month the loop failed silently must read
as failing, and a healthy schedule must read as healthy.

  python3 tests/test_runner_health.py      exit 1 on any failure
"""
import os
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ops"))
import runner_health as H  # noqa: E402

NOW = datetime(2026, 10, 30, 12, tzinfo=timezone.utc).timestamp()


def iso(days_ago, secs=0):
    t = NOW - days_ago * 86400 + secs
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def run(ago, conclusion="success", dur=900, status="completed", event="schedule"):
    return {"createdAt": iso(ago), "updatedAt": iso(ago, dur), "conclusion": conclusion,
            "status": status, "event": event}


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    g = lambda runs: H.grade_runs("w", runs, 2, 120, 30, NOW)  # noqa: E731

    october = [run(4, "failure", 31), run(1, "failure", 35)]
    check("October 2026: two 30-second failures and nothing else is FAIL", g(october)["verdict"] == "FAIL")
    check("never ran is FAIL", g([])["verdict"] == "FAIL")
    healthy = [run(d) for d in (1, 4, 8, 11, 15, 18, 22, 25, 29)]
    check("twice a week, all succeeding, is PASS", g(healthy)["verdict"] == "PASS")
    r = g(healthy[:-1] + [run(2, "success", 20)])
    check("a 20-second success is hollow (WARN)", r["verdict"] == "WARN" and "hollow" in r["detail"])
    r = g(healthy + [run(0.5, None, 0, "in_progress")])
    check("a run in progress for 12 hours is stuck (WARN)", r["verdict"] == "WARN" and "stuck" in r["detail"])
    r = g([run(29), run(25)])
    check("most scheduled runs missing is WARN", r["verdict"] == "WARN" and "scheduled runs" in r["detail"])
    r = g(healthy + [run(0.2, None, 0, "waiting", "push")])
    check("a release waiting for approval is named", "waiting for approval" in r["detail"])

    H.REPORTS = tempfile.mkdtemp(prefix="cto-reports-")
    os.makedirs(os.path.join(H.REPORTS, "daily"))
    REAL = "verdict: all prices agree\n" + "checked one model, one rate.\n" * 12
    with open(os.path.join(H.REPORTS, "daily", "2026-10-29.md"), "w") as f:
        f.write(REAL)
    check("a daily agent that reported yesterday is PASS", H.agent_row("daily", 1, NOW)["verdict"] == "PASS")
    check("a daily agent silent for 9 days is WARN", H.agent_row("daily", 1, NOW + 8 * 86400)["verdict"] == "WARN")
    check("an agent with no reports is FAIL", H.agent_row("none", 7, NOW)["verdict"] == "FAIL")
    os.makedirs(os.path.join(H.REPORTS, "broken"))
    with open(os.path.join(H.REPORTS, "broken", "2026-10-30.md"), "w") as f:
        f.write("Failed to authenticate: OAuth session expired and could not be refreshed\n")
    r = H.agent_row("broken", 1, NOW)
    check("2026-11-01: an error filed as a report is FAIL, never healthy",
          r["verdict"] == "FAIL" and "only an error" in r["detail"])
    with open(os.path.join(H.REPORTS, "daily", "2026-10-30.md"), "w") as f:
        f.write("Not logged in. Please run /login\n")
    r = H.agent_row("daily", 1, NOW)
    check("a real report followed by an error is WARN, and says so",
          r["verdict"] == "WARN" and "only an error" in r["detail"])
    with open(os.path.join(H.REPORTS, "broken", "2026-10-31.md"), "w") as f:
        f.write(REAL)
    check("a recovered agent reads healthy again", H.agent_row("broken", 1, NOW)["verdict"] == "PASS")

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
