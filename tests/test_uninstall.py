#!/usr/bin/env python3
"""Uninstall cleanup: removes only what CTO added, keeps everything else.
Runs the real script against a throwaway home and project.

  python3 tests/test_uninstall.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "uninstall.py")

USER_TOP = "# My rules\n\nAlways answer briefly.\n"
CTO_BLOCK = ("## token-coach rules (v2026-09-01)\n\n- Keep output short.\n\n"
             "### Canary\n\n- Start with the canary line.\n")
USER_AFTER = "## My other section\n\nNever use em dashes.\n"
PERSONAL_AT_END = "## token-coach personal rules (generated 2026-09-02)\n\n- Use haiku for search.\n"


class Box:
    def __init__(self, statusline_cmd=None, global_md=None, project_md=None, agents_symlink=False):
        self.dir = tempfile.mkdtemp(prefix="cto-uninst-")
        self.home = os.path.join(self.dir, "home")
        self.proj = os.path.join(self.dir, "proj")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.proj)
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        s = {"theme": "dark", "permissions": {"allow": ["Bash(ls:*)"]}}
        if statusline_cmd:
            s["statusLine"] = {"type": "command", "command": statusline_cmd, "padding": 0}
        with open(self.settings, "w") as f:
            json.dump(s, f)
        self.gmd = os.path.join(self.home, ".claude", "CLAUDE.md")
        if global_md is not None:
            open(self.gmd, "w").write(global_md)
        self.pmd = os.path.join(self.proj, "CLAUDE.md")
        if project_md is not None:
            open(self.pmd, "w").write(project_md)
        if agents_symlink:
            os.symlink(self.pmd, os.path.join(self.proj, "AGENTS.md"))

    def run(self, *args):
        env = dict(os.environ, HOME=self.home)
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.proj, env=env,
                              capture_output=True, text=True)

    def read(self, p):
        return open(p).read()

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    shim = 'python3 "/Users/x/.claude/token-coach/statusline.py"'

    # nothing installed
    b = Box()
    out = b.run().stdout
    check("nothing installed: says there is nothing to undo", "Nothing to undo" in out)
    b.close()

    # dry run changes nothing
    b = Box(shim, USER_TOP + "\n" + CTO_BLOCK + "\n" + USER_AFTER, PERSONAL_AT_END + "", True)
    before = (b.read(b.settings), b.read(b.gmd), b.read(b.pmd))
    out = b.run().stdout
    check("dry run lists the status line", "status line" in out)
    check("dry run lists rule blocks with a token cost", "rule block" in out and "tokens a session" in out)
    check("dry run changes no file", before == (b.read(b.settings), b.read(b.gmd), b.read(b.pmd)))
    check("symlinked AGENTS.md is listed once, not twice", out.count(os.path.realpath(b.pmd)) == 1)

    # apply
    out = b.run("--apply").stdout
    s = json.load(open(b.settings))
    check("apply removes the CTO status line", "statusLine" not in s)
    check("apply keeps every other setting", s.get("theme") == "dark" and s.get("permissions"))
    g = b.read(b.gmd)
    check("apply removes the rule block and its ### subsection", "token-coach rules" not in g and "Canary" not in g)
    check("apply keeps the user's text before and after", "Always answer briefly." in g and "Never use em dashes." in g)
    check("apply removes a block at the end of a file", "token-coach personal rules" not in b.read(b.pmd))
    check("AGENTS.md is still a symlink", os.path.islink(os.path.join(b.proj, "AGENTS.md")))
    bk = os.path.join(b.home, ".claude", "token-coach", "uninstall-backup")
    check("backups written before editing", os.path.isdir(bk) and sum(len(f) for _, _, f in os.walk(bk)) >= 3)
    check("closing lines give the real uninstall command",
          "claude plugin uninstall token-coach@token-coach-marketplace" in out)
    out2 = b.run("--apply").stdout
    check("second apply finds nothing (idempotent)", "Nothing to undo" in out2)
    b.close()

    # someone else's status line is left alone
    b = Box('bash "/Users/x/my-own-statusline.sh"')
    b.run("--apply")
    check("a status line that is not CTO's is untouched",
          json.load(open(b.settings)).get("statusLine", {}).get("command", "").endswith('my-own-statusline.sh"'))
    b.close()

    for name, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad}/{len(results)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
