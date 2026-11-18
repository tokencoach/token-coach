#!/usr/bin/env python3
"""CTO's data folder is private to its owner, like Claude Code's transcripts.

  python3 tests/test_private.py      exit 1 on any failure
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import private as P  # noqa: E402


def mode(p):
    return stat.S_IMODE(os.lstat(p).st_mode)


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    tmp = tempfile.mkdtemp(prefix="cto-private-")
    try:
        # -- an existing install made under the usual umask: 755 folders, 644 files
        base = os.path.join(tmp, "token-coach")
        os.makedirs(os.path.join(base, "session_state"))
        os.chmod(base, 0o755)
        os.chmod(os.path.join(base, "session_state"), 0o755)
        for name in ("history.jsonl", "session_state/a.json"):
            with open(os.path.join(base, name), "w") as f:
                f.write("{}\n")
            os.chmod(os.path.join(base, name), 0o644)
        script = os.path.join(base, "statusline.py")
        with open(script, "w") as f:
            f.write("print('x')\n")
        os.chmod(script, 0o755)
        outside = os.path.join(tmp, "outside.txt")
        with open(outside, "w") as f:
            f.write("not ours\n")
        os.chmod(outside, 0o644)
        os.symlink(outside, os.path.join(base, "link.txt"))

        check("an open folder is reported as open", P.is_private(base) is False)
        n = P.harden(base)
        check("the folder becomes 700", mode(base) == 0o700)
        check("subfolders become 700", mode(os.path.join(base, "session_state")) == 0o700)
        check("data files become 600", mode(os.path.join(base, "history.jsonl")) == 0o600
              and mode(os.path.join(base, "session_state/a.json")) == 0o600)
        check("an executable stays runnable by its owner (700)", mode(script) == 0o700)
        check("a symlink's target outside the folder is left alone", mode(outside) == 0o644)
        check("the folder now reads as private", P.is_private(base) is True)
        check("running it again changes nothing", n > 0 and P.harden(base) == 0)
        check("a missing folder is reported as not created", P.is_private(os.path.join(tmp, "nope")) is None
              and P.harden(os.path.join(tmp, "nope")) == 0)

        # -- the session-start hook tightens a real install, even with CTO switched off
        home = os.path.join(tmp, "home")
        real = os.path.join(home, ".claude", "token-coach")
        os.makedirs(real)
        os.chmod(real, 0o755)
        with open(os.path.join(real, "config.json"), "w") as f:
            json.dump({"level": "off"}, f)
        os.chmod(os.path.join(real, "config.json"), 0o644)
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "insight_nudge.py")],
                       input=json.dumps({"cwd": "/x/repo"}), capture_output=True, text=True,
                       env=dict(os.environ, HOME=home), timeout=60)
        check("session start makes an existing folder private, even when CTO is off",
              mode(real) == 0o700 and mode(os.path.join(real, "config.json")) == 0o600)

        # -- a fresh install: the first write creates the folder private
        home2 = os.path.join(tmp, "home2")
        os.makedirs(home2)
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "insight_nudge.py")],
                       input=json.dumps({"cwd": "/x/repo"}), capture_output=True, text=True,
                       env=dict(os.environ, HOME=home2), timeout=60)
        fresh = os.path.join(home2, ".claude", "token-coach")
        check("a fresh install creates the folder private", os.path.isdir(fresh) and mode(fresh) == 0o700)

        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "selfcheck.py"), "--json"],
                             capture_output=True, text=True, env=dict(os.environ, HOME=home), timeout=120)
        row = next((r for r in json.loads(out.stdout) if r["check"] == "data private"), {})
        check("selfcheck reports the folder private", row.get("verdict") == "PASS")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
