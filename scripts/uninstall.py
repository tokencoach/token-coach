#!/usr/bin/env python3
"""Leave nothing behind: undo what CTO added outside its own folder.

`claude plugin uninstall` removes the plugin's code, but three opt-in features
edit files that outlive it: the status line entry in ~/.claude/settings.json,
and the rule blocks in CLAUDE.md / AGENTS.md. A rule block left behind keeps
costing tokens in every session, which is the last thing a token tool should
leave you with. This finds them and, only with --apply, removes them.

  uninstall.py [--json]     show what would be removed (changes nothing)
  uninstall.py --apply      remove it; every edited file is backed up first

Only CTO's own additions are touched: a status line whose command points at
CTO's shim, and blocks under a "## token-coach ... rules" heading. Your data
folder (~/.claude/token-coach) is kept; the closing lines say how to remove it.
"""
import json
import os
import re
import shutil
import sys
import time

HOME = os.path.expanduser("~")
BASE = os.path.join(HOME, ".claude", "token-coach")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
PLUGIN = "token-coach@token-coach-marketplace"

# A block starts at a level-2 heading naming token-coach rules (both the rule
# packs and the personal rules write one) and runs to the next level-1 or
# level-2 heading, or the end of the file. ### subheadings stay inside it.
BLOCK_START = re.compile(r"^##\s+token-coach\b[^\n]*\brules\b", re.I)
BLOCK_END = re.compile(r"^#{1,2}\s")


def rule_files(cwd):
    """CLAUDE.md / AGENTS.md CTO may have written to, deduplicated by real
    path (AGENTS.md is often a symlink to CLAUDE.md; editing it twice would
    cut the wrong lines the second time)."""
    cands = [os.path.join(HOME, ".claude", "CLAUDE.md"),
             os.path.join(cwd, "CLAUDE.md"), os.path.join(cwd, "AGENTS.md"),
             os.path.join(cwd, ".claude", "CLAUDE.md")]
    seen, out = set(), []
    for p in cands:
        if os.path.isfile(p):
            real = os.path.realpath(p)
            if real not in seen:
                seen.add(real)
                out.append(real)
    return out


def find_blocks(text):
    """→ [(start_line, end_line_exclusive)] of CTO rule blocks, 0-based."""
    lines = text.split("\n")
    blocks, i = [], 0
    while i < len(lines):
        if BLOCK_START.match(lines[i]):
            j = i + 1
            while j < len(lines) and not BLOCK_END.match(lines[j]):
                j += 1
            blocks.append((i, j))
            i = j
        else:
            i += 1
    return blocks


def strip_blocks(text):
    lines = text.split("\n")
    drop = set()
    for s, e in find_blocks(text):
        drop.update(range(s, e))
    kept = [l for n, l in enumerate(lines) if n not in drop]
    out = "\n".join(kept)
    out = re.sub(r"\n{3,}", "\n\n", out)          # no hole where a block was
    return out.rstrip("\n") + "\n" if out.strip() else ""


def ours_statusline():
    """→ the statusLine command if it is CTO's, else None."""
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return None
    cmd = ((s.get("statusLine") or {}).get("command") or "") if isinstance(s, dict) else ""
    return cmd if "token-coach" in cmd else None


def plan(cwd):
    items = []
    cmd = ours_statusline()
    if cmd:
        items.append({"kind": "statusline", "path": SETTINGS,
                      "what": "the CTO status line entry", "detail": cmd})
    for p in rule_files(cwd):
        with open(p, encoding="utf-8") as f:
            text = f.read()
        for s, e in find_blocks(text):
            block = "\n".join(text.split("\n")[s:e])
            items.append({"kind": "rules", "path": p,
                          "what": f"rule block, lines {s + 1} to {e}",
                          "detail": text.split("\n")[s].strip(),
                          "tokens": max(1, len(block) // 4)})
    return items


def backup(path, stamp):
    dest_dir = os.path.join(BASE, "uninstall-backup", stamp)
    os.makedirs(dest_dir, mode=0o700, exist_ok=True)
    dest = os.path.join(dest_dir, path.strip(os.sep).replace(os.sep, "__"))
    shutil.copy2(path, dest)
    return dest


def apply(items):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    done = []
    if any(i["kind"] == "statusline" for i in items):
        backup(SETTINGS, stamp)
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
        s.pop("statusLine", None)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
            f.write("\n")
        done.append(f"removed the status line entry from {SETTINGS}")
    for path in sorted({i["path"] for i in items if i["kind"] == "rules"}):
        backup(path, stamp)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(strip_blocks(text))
        done.append(f"removed CTO rule blocks from {path}")
    return done, os.path.join(BASE, "uninstall-backup", stamp)


def closing():
    return [
        "To finish, in a terminal:",
        f"  claude plugin uninstall {PLUGIN}",
        "Your CTO data folder is kept either way (Claude Code's --keep-data flag",
        f"covers a different folder). Remove it yourself when you are sure: {BASE}",
        "If you set up a weekly digest schedule, remove it where you created it.",
    ]


def main():
    args = sys.argv[1:]
    cwd = os.getcwd()
    items = plan(cwd)
    if "--json" in args and "--apply" not in args:
        print(json.dumps({"would_remove": items, "data_folder_kept": BASE,
                          "finish": f"claude plugin uninstall {PLUGIN}"}, indent=1))
        return 0
    if "--apply" not in args:
        if not items:
            print("CTO added nothing outside its own folder here. Nothing to undo.")
        else:
            print("CTO would remove (nothing changed yet):")
            for i in items:
                extra = f", about {i['tokens']} tokens a session" if i.get("tokens") else ""
                print(f"  {i['what']} in {i['path']}{extra}")
            print("\nRun again with --apply to remove them; each file is backed up first.")
        print()
        print("\n".join(closing()))
        return 0
    if not items:
        print("Nothing to undo: CTO added nothing outside its own folder here.")
    else:
        done, where = apply(items)
        for d in done:
            print(f"  {d}")
        print(f"\nBackups: {where}")
    print()
    print("\n".join(closing()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
