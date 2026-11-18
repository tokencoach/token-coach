#!/usr/bin/env python3
"""A machine that has never seen CTO: the public export, an empty home, offline.
Every hook and every command's preprocessor must run without a traceback, every
script a command or playbook names must exist in the export, and nothing may be
written outside CTO's own folder. Operating plan §4, "fresh-install path".

Runs what subscribers get (ops/export_plugin.py), so a file that exists in this
repo but never ships shows up here as the failure it would be for them.

  python3 tests/test_clean_machine.py      exit 1 on any failure
"""
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
HOOK_BUDGET_S = 5.0                  # UserPromptSubmit runs before every prompt
ARGUMENTS = "rename a function across three files"


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    tmp = tempfile.mkdtemp(prefix="cto-clean-")
    plugin = os.path.join(tmp, "plugin")
    subprocess.run([sys.executable, os.path.join(ROOT, "ops", "export_plugin.py"), plugin],
                   check=True, capture_output=True)
    home = os.path.join(tmp, "home")
    work = os.path.join(tmp, "work")
    os.makedirs(home)
    os.makedirs(work)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TOKEN_COACH_", "CLAUDE_"))}
    env.update(HOME=home, CLAUDE_PLUGIN_ROOT=plugin, CLAUDE_PROJECT_DIR=work, TOKEN_COACH_OFFLINE="1")

    def bad(r):
        return r.returncode != 0 or "Traceback" in (r.stderr or "")

    # 1. every script imports: catches a module that does not ship
    fails = []
    for path in sorted(glob.glob(os.path.join(plugin, "scripts", "*.py"))):
        name = os.path.basename(path)[:-3]
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {os.path.dirname(path)!r}); import {name}"],
                           env=env, cwd=work, capture_output=True, text=True)
        if bad(r):
            fails.append(f"{name}: {r.stderr.strip().splitlines()[-1][:100] if r.stderr.strip() else r.returncode}")
    check(f"every shipped script imports on an empty machine{': ' + '; '.join(fails) if fails else ''}", not fails)

    # 2. everything commands and playbooks point at exists in the export
    missing = []
    for doc in glob.glob(os.path.join(plugin, "commands", "*.md")) + glob.glob(os.path.join(plugin, "playbooks", "*.md")):
        with open(doc, errors="replace") as f:
            text = f.read()
        for rel in re.findall(r"(?:\$\{CLAUDE_PLUGIN_ROOT\}|PLUGIN_ROOT)/((?:scripts|playbooks|skills|tools)/[\w./-]+?\.(?:py|md|json))", text):
            if not os.path.exists(os.path.join(plugin, rel)):
                missing.append(f"{os.path.basename(doc)} -> {rel}")
    check(f"every file a command or playbook names ships{': ' + '; '.join(missing) if missing else ''}", not missing)

    # 3. the hooks, as Claude Code would run them, first ever session
    transcript = os.path.join(home, ".claude", "projects", "-work", "s1.jsonl")
    os.makedirs(os.path.dirname(transcript))
    with open(transcript, "w") as f:
        f.write(json.dumps({"type": "user", "timestamp": "2026-11-01T10:00:00Z", "sessionId": "s1", "cwd": work,
                            "message": {"role": "user", "content": "hello"}}) + "\n")
        f.write(json.dumps({"type": "assistant", "timestamp": "2026-11-01T10:00:05Z", "sessionId": "s1", "cwd": work,
                            "message": {"id": "m1", "model": "claude-sonnet-5-5", "role": "assistant", "content": [],
                                        "usage": {"input_tokens": 100, "output_tokens": 20}}}) + "\n")
    with open(os.path.join(plugin, "hooks", "hooks.json")) as f:
        hooks = json.load(f)["hooks"]
    base_in = {"session_id": "s1", "transcript_path": transcript, "cwd": work}
    extra = {"SessionStart": {"source": "startup"}, "UserPromptSubmit": {"prompt": "hello there"},
             "SessionEnd": {"reason": "clear"}}
    for event in ("SessionStart", "UserPromptSubmit", "SessionEnd"):
        for group in hooks.get(event, []):
            for h in group["hooks"]:
                cmd = h["command"].replace("${CLAUDE_PLUGIN_ROOT}", plugin)
                t0 = time.time()
                r = subprocess.run(["bash", "-c", cmd], input=json.dumps({**base_in, **extra[event], "hook_event_name": event}),
                                   env=env, cwd=work, capture_output=True, text=True)
                took = time.time() - t0
                check(f"{event} hook runs clean", not bad(r))
                if event == "UserPromptSubmit":
                    check(f"{event} is fast enough to sit before every prompt ({took:.1f}s)", took < HOOK_BUDGET_S)
                if event == "SessionStart" and group.get("matcher", "startup") == "startup":
                    check("the first session gets the welcome", "CTO" in r.stdout)
                if event == "SessionStart" and group.get("matcher") == "resume":
                    check("the resume hook is silent on a fresh start", r.stdout.strip() == "")

    # 4. what each command runs before Claude sees it
    for path in sorted(glob.glob(os.path.join(plugin, "commands", "*.md"))):
        with open(path) as f:
            lines = [ln for ln in f.read().splitlines() if ln.startswith("!`") and ln.endswith("`")]
        for ln in lines:
            cmd = ln[2:-1].replace("${CLAUDE_PLUGIN_ROOT}", plugin).replace("$ARGUMENTS", ARGUMENTS)
            r = subprocess.run(["bash", "-c", cmd], env=env, cwd=work, capture_output=True, text=True)
            short = re.sub(r".*/scripts/", "", ln[2:-1])[:40]
            check(f"/{os.path.basename(path)[:-3]} preprocessor runs clean: {short}", not bad(r))

    # 5. the manifest, as Claude Code reads it (no sign-in needed)
    if shutil.which("claude"):
        r = subprocess.run(["claude", "plugin", "validate", os.path.join(plugin, ".claude-plugin", "plugin.json")],
                           env={**os.environ}, cwd=work, capture_output=True, text=True)
        check("claude plugin validate passes on the export", r.returncode == 0)

    # 6. it stayed in its own folder, and the folder is private
    base = os.path.join(home, ".claude", "token-coach")
    check("CTO made its folder", os.path.isdir(base))
    if os.path.isdir(base):
        check("only this account can open it", stat.S_IMODE(os.stat(base).st_mode) == 0o700)
    strays = []
    for dirpath, _, names in os.walk(home):
        for n in names:
            p = os.path.join(dirpath, n)
            if not p.startswith(base + os.sep) and p != transcript:
                strays.append(os.path.relpath(p, home))
    workfiles = [os.path.join(d, n) for d, _, ns in os.walk(work) for n in ns]
    check(f"nothing written outside it{': ' + ', '.join(strays[:5]) if strays else ''}", not strays)
    check("nothing written into the user's project", not workfiles)

    # 7. offline really means offline, and sharing starts off
    with open(os.path.join(base, "config.json")) if os.path.exists(os.path.join(base, "config.json")) else open(os.devnull) as f:
        raw = f.read()
    check("sharing is off on a new machine", json.loads(raw or "{}").get("share") is not True)

    # 8. uninstall finds nothing left behind outside its folder
    r = subprocess.run([sys.executable, os.path.join(plugin, "scripts", "uninstall.py"), "--json"],
                       env=env, cwd=work, capture_output=True, text=True)
    check("uninstall has nothing to remove outside its folder", not bad(r) and json.loads(r.stdout)["would_remove"] == [])

    shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
