#!/usr/bin/env python3
"""CTO's data folder is private to the account that owns it.

Claude Code keeps its own transcripts at 700/600. CTO's folder holds numbers
derived from those transcripts (costs, project folder names, its own advice),
so it must be no easier to read than the source. Python creates files 644 and
folders 755 under the usual umask, which lets any other account on the machine
read them. This closes that.

The folder mode is what matters: once it is 700, no other account can open
anything inside it, whatever the file modes say. Files are tightened too, so a
copied or backed-up folder stays private.

  private.py            tighten the folder now and report
  private.py --check    report only; exit 1 if the folder is open to others
"""
import os
import stat
import sys

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
DIR_MODE, FILE_MODE, EXEC_MODE = 0o700, 0o600, 0o700


def ensure(base=BASE):
    """Create the folder if needed, private from the start. makedirs' mode is
    only applied to the leaf, and only on creation, so chmod regardless."""
    try:
        os.makedirs(base, mode=DIR_MODE, exist_ok=True)
        if stat.S_IMODE(os.stat(base).st_mode) != DIR_MODE:
            os.chmod(base, DIR_MODE)
    except OSError:
        pass


def harden(base=BASE):
    """Tighten every folder and file under base. Never follows a symlink, so a
    link pointing outside the folder is left alone. Returns how many changed."""
    if not os.path.isdir(base):
        return 0
    changed = 0

    def tighten(path, mode):
        nonlocal changed
        try:
            if stat.S_IMODE(os.lstat(path).st_mode) != mode:
                os.chmod(path, mode)
                changed += 1
        except OSError:
            pass

    tighten(base, DIR_MODE)
    for root, dirs, files in os.walk(base, followlinks=False):
        for d in dirs:
            p = os.path.join(root, d)
            if not os.path.islink(p):
                tighten(p, DIR_MODE)
        for f in files:
            p = os.path.join(root, f)
            if os.path.islink(p):
                continue
            try:
                executable = os.lstat(p).st_mode & 0o111
            except OSError:
                continue
            tighten(p, EXEC_MODE if executable else FILE_MODE)
    return changed


def is_private(base=BASE):
    """True when no other account can reach the folder; None when it does not exist yet."""
    try:
        return not (stat.S_IMODE(os.stat(base).st_mode) & 0o077)
    except OSError:
        return None


def main():
    if "--check" in sys.argv[1:]:
        p = is_private()
        print({True: "private (only you can open it)", False: "open to other accounts on this machine",
               None: "not created yet"}[p] + f": {BASE}")
        return 1 if p is False else 0
    n = harden()
    print(f"{BASE}: private, {n} item(s) tightened")
    return 0


if __name__ == "__main__":
    sys.exit(main())
