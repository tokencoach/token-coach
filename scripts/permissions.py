#!/usr/bin/env python3
"""CTO permissions readout: what Claude Code may do here without asking you.

Claude Code's `/permissions` lists the rules. This reads the same settings
files and says what they add up to, in plain words: what runs without a
prompt, what always asks, what is blocked, and which rules are wider than they
look. CTO only reads. It never edits a settings file; every fix is a rule for
you to add or remove with `/permissions`.

Local and read-only. Rule text is shown to you and sent nowhere.

What it cannot see: flags a session was started with (`--permission-mode`,
`--dangerously-skip-permissions`, `--allowedTools`), a mode changed with
Shift+Tab, and "don't ask again" answers that last only until the session ends.

  permissions.py [--json]
"""
import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")
CWD = os.getcwd()
SOURCE = "https://code.claude.com/docs/en/permissions"
MODES = {
    "default": "Manual: asks before file edits, shell commands and web fetches",
    "manual": "Manual: asks before file edits, shell commands and web fetches",
    "acceptEdits": "Accept edits: edits files in this folder without asking; still asks for most shell commands",
    "plan": "Plan: reads and explores, does not edit your files",
    "auto": "Auto: no routine prompts; a classifier reviews shell commands and network requests instead of you",
    "dontAsk": "Don't ask: anything not already allowed is refused, nothing prompts",
    "bypassPermissions": "Bypass: skips permission prompts, including writes to .git and .claude",
}
# an allow rule on one of these lets Claude run code of its own choosing
INTERPRETERS = ("python", "python3", "node", "bash", "sh", "zsh", "ruby", "perl", "npx", "uvx",
                "deno", "bun", "eval", "xargs", "env", "osascript", "pwsh", "powershell")
RISKY = (
    (r"^(sudo|su|doas)\b", "runs commands as administrator"),
    (r"^rm\b", "deletes files"),
    (r"^git\s+push\b", "pushes to a remote"),
    (r"^git\s+(reset|clean|checkout|restore)\b", "can discard uncommitted work"),
    (r"^(curl|wget|nc|scp|rsync|ssh)\b", "sends or fetches data over the network"),
    (r"^(npm|pnpm|yarn)\s+publish\b|^(twine|cargo)\s+(upload|publish)\b", "publishes a package"),
    (r"^(docker|kubectl|terraform|aws|gcloud|az|wrangler|vercel|fly)\b", "can change live infrastructure"),
    (r"^(chmod|chown|kill|pkill|launchctl|systemctl|crontab)\b", "changes system state"),
    (r"^gh\b", "acts on GitHub as you"),
)
SECRET_FILES = (".env", ".env.local", ".env.production", "credentials.json", "secrets.json", ".npmrc", "id_rsa")


def jload(p):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def git_root():
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           timeout=4, cwd=CWD)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


def managed_path():
    if sys.platform == "darwin":
        return "/Library/Application Support/ClaudeCode/managed-settings.json"
    if os.name == "nt":
        return r"C:\Program Files\ClaudeCode\managed-settings.json"
    return "/etc/claude-code/managed-settings.json"


def sources():
    """[(scope, path)] in the order Claude Code ranks them, highest first."""
    root = git_root() or CWD
    out = [("managed", managed_path()),
           ("local", os.path.join(root, ".claude", "settings.local.json")),
           ("project", os.path.join(CWD, ".claude", "settings.json"))]
    if os.path.realpath(root) != os.path.realpath(CWD):
        out.append(("project", os.path.join(root, ".claude", "settings.json")))
    out.append(("user", os.path.join(HOME, ".claude", "settings.json")))
    return out


def body(rule):
    """'Bash(git push:*)' -> ('Bash', 'git push:*'); 'Bash' -> ('Bash', None)."""
    m = re.match(r"^([^()]+)\((.*)\)$", rule.strip(), re.S)
    return (m.group(1).strip(), m.group(2).strip()) if m else (rule.strip(), None)


def scan():
    rules = {"allow": [], "ask": [], "deny": []}
    found, mode, mode_from = [], None, None
    dirs, flags = [], {}
    for scope, path in sources():
        d = jload(path)
        if d is None:
            continue
        found.append({"scope": scope, "path": path.replace(HOME, "~")})
        p = d.get("permissions") if isinstance(d.get("permissions"), dict) else {}
        for k in rules:
            for r in p.get(k) or []:
                if isinstance(r, str) and (scope, r) not in [(x["scope"], x["rule"]) for x in rules[k]]:
                    rules[k].append({"rule": r, "scope": scope})
        if mode is None and p.get("defaultMode"):
            mode, mode_from = str(p["defaultMode"]), scope
        dirs += [x for x in p.get("additionalDirectories") or [] if isinstance(x, str) and x not in dirs]
        for k in ("disableBypassPermissionsMode", "disableAutoMode"):
            if p.get(k) and k not in flags:
                flags[k] = p[k]
        sb = d.get("sandbox") if isinstance(d.get("sandbox"), dict) else {}
        for k in ("enabled", "autoAllowBashIfSandboxed"):
            if k in sb and f"sandbox.{k}" not in flags:
                flags[f"sandbox.{k}"] = sb[k]
        if d.get("enableAllProjectMcpServers") and "enableAllProjectMcpServers" not in flags:
            flags["enableAllProjectMcpServers"] = True
        hooks = d.get("hooks") if isinstance(d.get("hooks"), dict) else {}
        n = sum(len(h.get("hooks") or []) for v in hooks.values() if isinstance(v, list)
                for h in v if isinstance(h, dict))
        flags["hook_commands"] = flags.get("hook_commands", 0) + n
    secrets = [f for f in SECRET_FILES if os.path.exists(os.path.join(CWD, f))]
    return {"cwd": CWD.replace(HOME, "~"), "files": found, "mode": mode or "default",
            "mode_from": mode_from, "rules": rules, "additional_dirs": dirs, "flags": flags,
            "secret_files": secrets, "source": SOURCE}


def findings(s):
    """-> [(level, what, fix)], worst first. level: '!!' act now, '!' worth a look, 'i' good to know."""
    out = []
    allow = [(x["rule"], x["scope"]) + body(x["rule"]) for x in s["rules"]["allow"]]
    deny = [body(x["rule"]) for x in s["rules"]["deny"]]
    f = s["flags"]
    if s["mode"] == "bypassPermissions":
        out.append(("!!", f"Every session here starts in bypass mode (set in {s['mode_from']} settings): "
                          "nothing asks before a command, an edit or a delete.",
                    'Set "defaultMode" to "default" or "acceptEdits". Keep bypass for a container or VM.'))
    elif s["mode"] == "auto":
        out.append(("i", "Sessions start in auto mode: a classifier, not you, reviews shell commands "
                         "and network requests.",
                    "Fine for trusted repos. Add ask rules for the few commands you always want to see."))
    wide = [r for r, _, tool, spec in allow if tool in ("Bash", "*") and spec in (None, "*", ":*")]
    if wide:
        out.append(("!!", f"Any shell command runs without asking (allow rule {wide[0]}).",
                    "Remove it in /permissions and allow the specific commands you repeat, for "
                    "example Bash(npm test) or Bash(git status)."))
    interp, risky = [], []
    for r, _, tool, spec in allow:
        if tool not in ("Bash", "PowerShell") or not spec or r in wide:
            continue
        first = re.split(r"[\s:]", spec, 1)[0].split("/")[-1]
        if first in INTERPRETERS and re.search(r"[*]", spec):
            interp.append(r)
            continue
        for pat, why in RISKY:
            # an exact command is what was approved once; only a wildcard is wider than it looks
            if "*" in spec and re.search(pat, spec):
                risky.append((r, why))
                break
    if interp and not wide:
        out.append(("!", f"{len(interp)} allow rule(s) let Claude run code it writes itself without "
                         f"asking: {', '.join(interp[:4])}. A wildcard on an interpreter is close to "
                         "allowing every command.",
                    "Narrow each to the script you mean, for example Bash(python3 scripts/test.py)."))
    if risky and not wide:
        shown = "; ".join(f"{r} ({why})" for r, why in risky[:4])
        out.append(("!", f"{len(risky)} allow rule(s) cover actions that are hard to undo: {shown}.",
                    "Move them from allow to ask in /permissions, so they still work but you see each one."))
    for tool, what in (("Write", "create or overwrite"), ("Edit", "edit")):
        if any(t == tool and sp in (None, "*", "**") for _, _, t, sp in allow) and s["mode"] in ("default", "manual"):
            out.append(("i", f"Claude may {what} any file in the working folders without asking "
                             f"(allow rule {tool}).",
                        "This is the same as accept-edits mode. Narrow it to a folder, for example "
                        f"{tool}(src/**), if that is wider than you meant."))
    if any(t == "WebFetch" and sp in (None, "*") for _, _, t, sp in allow):
        out.append(("!", "Claude may fetch any web address without asking. A page with hidden "
                         "instructions could have it send your code somewhere.",
                    "Allow the sites you use, for example WebFetch(domain:docs.python.org)."))
    if any(t.startswith("mcp__") and "*" in t for _, _, t, _ in allow):
        out.append(("i", "Every tool of at least one connected server runs without asking.",
                    "Check with /mcp which servers can write or send, and move those tools to ask."))
    if s["secret_files"] and not any(t == "Read" and sp and ".env" in sp or t == "Read" and sp and "secret" in sp
                                     for t, sp in deny):
        out.append(("!", f"Claude can read {', '.join(s['secret_files'][:3])} in this folder: reads "
                         "inside the working folder never ask.",
                    "Add deny rules in /permissions: Read(./.env), Read(./.env.*) and Read(./secrets/**)."))
    if f.get("enableAllProjectMcpServers"):
        out.append(("i", "Servers listed in a project's .mcp.json start without asking "
                         "(enableAllProjectMcpServers).",
                    "Turn it off if you open repositories you did not write."))
    if s["additional_dirs"]:
        out.append(("i", f"Claude can also read and edit outside this folder: {', '.join(s['additional_dirs'][:3])}.",
                    "Remove any you no longer need from additionalDirectories."))
    if not f.get("sandbox.enabled") and (wide or interp):
        out.append(("i", "The sandbox is off, so wide shell rules have no second barrier.",
                    "Turn it on with /sandbox: it limits what shell commands can touch at the "
                    "operating-system level."))
    order = {"!!": 0, "!": 1, "i": 2}
    return sorted(out, key=lambda x: order[x[0]])


def render(s):
    fs = findings(s)
    r = s["rules"]
    print(f"WHAT CLAUDE CODE MAY DO IN {s['cwd']}")
    if not s["files"]:
        print("  No settings files found: Claude Code's defaults apply.")
    else:
        print("  Read from: " + ", ".join(f"{x['scope']} ({x['path']})" for x in s["files"]))
    print(f"\n  New sessions start in: {MODES.get(s['mode'], s['mode'])}")
    print("  Without asking, always: read and search files in this folder; a built-in set of "
          "read-only shell commands")
    print(f"  Without asking, by your rules: {len(r['allow'])} allow rule(s)"
          + (": " + ", ".join(x["rule"] for x in r["allow"][:6]) + (" ..." if len(r["allow"]) > 6 else "")
             if r["allow"] else ""))
    print(f"  Always asks: {len(r['ask'])} ask rule(s)" + (": " + ", ".join(x["rule"] for x in r["ask"][:4]) if r["ask"] else ""))
    print(f"  Never: {len(r['deny'])} deny rule(s)" + (": " + ", ".join(x["rule"] for x in r["deny"][:4]) if r["deny"] else ""))
    hk = s["flags"].get("hook_commands", 0)
    print(f"  Sandbox: {'on' if s['flags'].get('sandbox.enabled') else 'off'} · hook commands that run on their own: {hk}")
    if not fs:
        print("\n  Nothing here is wider than it looks.")
    else:
        print("\n  WORTH KNOWING")
        for lvl, what, fix in fs:
            print(f"  {lvl:<2} {what}\n     THE FIX: {fix}")
    print("\n  CTO only reads these files. Change rules with /permissions. It cannot see a mode set "
          "with a flag or Shift+Tab,\n  or 'don't ask again' answers that last one session. "
          f"Rules: {SOURCE}")


def main():
    s = scan()
    if "--json" in sys.argv[1:]:
        s["findings"] = [{"level": a, "what": b, "fix": c} for a, b, c in findings(s)]
        print(json.dumps(s, indent=1))
        return 0
    render(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
