#!/usr/bin/env python3
"""Workflow guards: a gate that cannot fail is worse than no gate.

On 2026-10-31 the SkillSpector step printed DO_NOT_INSTALL and passed, because
`cmd | tee` under GitHub's default `bash -e` returns tee's status. Every step
that pipes must run under `shell: bash` (which adds -o pipefail) or handle the
status itself (PIPESTATUS, `set +e`).

  python3 tests/test_workflows.py      exit 1 on any failure
"""
import glob
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
WF = os.path.join(HERE, "..", ".github", "workflows")
PIPE = re.compile(r"[^|]\|[^|]")


def main():
    results = []
    for path in sorted(glob.glob(os.path.join(WF, "*.yml"))):
        with open(path) as f:
            wf = yaml.safe_load(f)
        for job_name, job in (wf.get("jobs") or {}).items():
            default = ((job.get("defaults") or {}).get("run") or {}).get("shell")
            for i, step in enumerate(job.get("steps") or []):
                run = step.get("run")
                if not run or not PIPE.search(run):
                    continue
                shell = step.get("shell") or default
                handled = "PIPESTATUS" in run or "set +e" in run
                ok = shell == "bash" or handled
                results.append((f"{os.path.basename(path)} {job_name} step {i + 1} "
                                f"({step.get('name') or run.splitlines()[0][:40]}) keeps its exit status", ok))
    if not results:
        results.append(("found piped steps to check", False))
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
