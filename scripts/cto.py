#!/usr/bin/env python3
"""cto: the CLI. Four commands for people, one group for maintainers.

The CLI reaches the team buyer (CI, pipelines, shell scripts) without an app,
and the MCP server consumes the same scripts. Each command shells out to the
script that owns the behaviour, so there is exactly one implementation of it.

  cto status [spend|trends|digest|worth|headroom|journey|skill|live|learned]
  cto task "<goal or draft prompt>"
  cto plan [--pay N | --api | plain words]
  cto settings [show | level on|quiet|off | sync on|off|now | share | uninstall]
  cto dev check | eval | links | sync | publish | outcomes

Contract, which the MCP server and CI can rely on:
  * --json wherever a structured form exists. Where one does not, the CLI says
    so instead of pretending, because a fake JSON wrapper around prose is worse
    than an honest "not yet".
  * Exit codes: 0 nothing needs attention, 1 a finding does, 2 usage error.
    `cto task` exits 1 when the work contains a step to confirm before it runs,
    so a pipeline can stop for a human there.
  * Analysis is local. Network: `dev links` checks citations, and `settings
    sync now` / `dev sync` fetch technique and price updates. Nothing else.

The old names (report, digest, worth, resolve, prompt, check, eval, links,
qualify...) still work, unlisted, so nothing already scripted breaks.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "tools")

USER = [
    ("status",   "how it is going: stage, this week and why, whether CTO has paid off"),
    ("task",     "before one piece of work: what is worth doing, what to skip, what to confirm"),
    ("plan",     "are you on the right Claude plan (--pay N | --api | plain words)"),
    ("settings", "on, quiet or off; technique updates; the outcome report"),
]
# status view -> (script, fixed args, has --json)
VIEWS = {
    "spend":    ("usage_report.py",  [], False),
    "trends":   ("trends.py",        [], False),
    "digest":   ("weekly_digest.py", [], True),
    "worth":    ("value_report.py",  [], True),
    "headroom": ("headroom.py",      [], True),
    "journey":  ("journey.py",       [], True),
    "skill":    ("proficiency.py",   [], True),
    "live":     ("live.py",          [], True),
    "learned":  ("personal.py", ["show"], True),
    "cache":    ("cache_report.py",  [], True),
    "permissions": ("permissions.py", [], True),
    "job":      ("job_plan.py",      [], True),
    "work":     ("verticals.py",     [], True),
}
DEV = {
    "check":    ("selfcheck.py",     [], True,  "is CTO itself still telling the truth"),
    "eval":     ("eval_resolver.py", [], True,  "resolver accuracy, tuned set and held-out"),
    "links":    ("linkcheck.py",     [], True,  "verify every citation (networked)"),
    "sync":     ("corpus.py", ["sync", "--force"], False, "fetch technique and price updates now (networked)"),
    "publish":  ("corpus.py", ["publish"], False, "validate the corpus, bump its version, write the manifest"),
    "outcomes": ("outcomes.py",      [], True,  "the outcome report this install would share"),
}
# old name -> new route, kept working but unlisted
ALIASES = {
    "report": ["status", "spend"], "digest": ["status", "digest"],
    "headroom": ["status", "headroom"], "worth": ["status", "worth"],
    "journey": ["status", "journey"], "skill": ["status", "skill"],
    "live": ["status", "live"], "check": ["dev", "check"], "eval": ["dev", "eval"],
    "links": ["dev", "links"], "spend": ["status", "spend"], "trends": ["status", "trends"],
}


def has_claude_history():
    import glob
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    return bool(glob.glob(os.path.join(root, "*", "*.jsonl")))


def usage():
    print("cto: your token coach\n")
    w = max(len(k) for k, _ in USER)
    for k, purpose in USER:
        print(f"  cto {k:<{w}}  {purpose}")
    print(f"\n  status views: {', '.join(VIEWS)}")
    print(f"  maintainers:  cto dev {' | '.join(DEV)}")
    print("  handoff lives in the plugin (/token-coach:handoff): it needs the model.")
    print("\n  --json where a structured form exists")
    print("  exit codes: 0 nothing needs attention, 1 a finding does, 2 usage error")


def run(script, args, capture=False):
    path = script if os.path.isabs(script) else os.path.join(HERE, script)
    try:
        return subprocess.run([sys.executable, path] + args,
                              capture_output=capture, text=True)
    except KeyboardInterrupt:
        sys.exit(130)


def code(p):
    # 1 is the scripts' "a finding needs attention"; anything else odd is 1 too
    return p.returncode if p.returncode in (0, 1) else 1


def load(p):
    try:
        return json.loads(p.stdout)
    except (ValueError, TypeError):
        return None


def status(rest, as_json):
    if rest and rest[0] in VIEWS:
        script, fixed, has_json = VIEWS[rest[0]]
        if as_json and not has_json:
            print(f"cto status {rest[0]}: no structured output yet. Run without --json.",
                  file=sys.stderr)
            return 2
        return code(run(script, fixed + rest[1:] + (["--json"] if as_json else [])))
    if rest:
        print(f"cto status: unknown view '{rest[0]}'. Views: {', '.join(VIEWS)}", file=sys.stderr)
        return 2
    if as_json:
        parts = {k: run(VIEWS[k][0], ["--json"], capture=True) for k in ("journey", "digest", "worth")}
        print(json.dumps({k: load(p) for k, p in parts.items()}, indent=1))
        return max(code(p) for p in parts.values())
    a = run("journey.py", [])
    b = run("weekly_digest.py", [])
    return max(code(a), code(b))


def task(rest, as_json):
    text = " ".join(rest).strip()
    if not text:
        print('usage: cto task "<goal or draft prompt>"', file=sys.stderr)
        return 2
    r = run("knowledge.py", ["resolve", text, "--json"], capture=True)
    resolved = load(r) or {}
    asks = bool(resolved.get("ask_before_proceeding"))
    if as_json:
        p = run("knowledge.py", ["prompt-design", text, "--json"], capture=True)
        print(json.dumps({"resolve": resolved, "prompt": load(p)}, indent=1))
    else:
        run("knowledge.py", ["resolve", text])
        run("knowledge.py", ["prompt-design", text])
    return 1 if asks else 0


def plan(rest, as_json):
    args = list(rest)
    if args and not args[0].startswith("--"):
        args = ["--from-text"] + args
    return code(run("plan_advisor.py", args + (["--json"] if as_json else [])))


def dev(rest, as_json):
    if not rest or rest[0] not in DEV:
        print(f"cto dev: one of {', '.join(DEV)}", file=sys.stderr)
        return 2
    script, fixed, has_json, _ = DEV[rest[0]]
    if as_json and not has_json:
        print(f"cto dev {rest[0]}: no structured output. Run without --json.", file=sys.stderr)
        return 2
    return code(run(script, fixed + rest[1:] + (["--json"] if as_json else [])))


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("help", "-h", "--help"):
        usage()
        return 0
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    if not args:
        usage()
        return 2
    cmd, rest = args[0], args[1:]

    if cmd == "qualify":            # the standalone, zero-install qualifier
        return code(run(os.path.join(TOOLS, "qualify.py"), rest))
    if cmd in ("resolve", "prompt"):
        # old single-purpose names: keep their exact behaviour
        sub = "resolve" if cmd == "resolve" else "prompt-design"
        return code(run("knowledge.py", [sub] + rest + (["--json"] if as_json else [])))
    if cmd in ALIASES:
        cmd, rest = ALIASES[cmd][0], ALIASES[cmd][1:] + rest

    if cmd in ("status", "plan") and not has_claude_history():
        detail = ("No Claude Code history on this machine, so there is nothing to report on "
                  "spend or plans here. `cto task \"<what you are about to do>\"` works anywhere.")
        if as_json:                      # --json always prints JSON, so scripts and CI can parse it
            print(json.dumps({"status": "no_history", "detail": detail}))
        else:
            print(detail, file=sys.stderr)
        return 0
    if cmd == "status":
        return status(rest, as_json)
    if cmd == "task":
        return task(rest, as_json)
    if cmd == "plan":
        return plan(rest, as_json)
    if cmd == "settings":
        return code(run("settings.py", rest + (["--json"] if as_json else [])))
    if cmd == "dev":
        return dev(rest, as_json)
    print(f"cto: unknown command '{cmd}'. Run `cto help`.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
