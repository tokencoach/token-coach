#!/usr/bin/env python3
"""token-coach context audit.

Estimates the *fixed context tax* of the current project: everything that is
loaded into every Claude Code session before you type a word (CLAUDE.md files
and their @-imports, MCP server configs, hooks, memory index, commands/agents/
skills metadata). Token estimates use ~4 chars/token.

What this can't see offline: the exact token size of MCP tool definitions and
the built-in system prompt — run /context inside a session for live numbers.
Entirely local; no network calls.
"""
import json
import os
import re
from glob import glob

HOME = os.path.expanduser("~")
CWD = os.getcwd()


def est_tokens(nbytes):
    return max(1, nbytes // 4)


def fsize(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def tilde(path):
    return path.replace(HOME, "~")


rows = []          # (scope, label, tokens, note)
notes = []


def add_file(scope, path, note=""):
    s = fsize(path)
    if s is None:
        return False
    rows.append((scope, tilde(path), est_tokens(s), note))
    return True


def scan_imports(scope, path):
    """CLAUDE.md can @-import other files; those load too."""
    try:
        fh = open(path, errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            m = re.match(r"^@([^\s]+)", line.strip())
            if not m:
                continue
            ip = os.path.expanduser(m.group(1))
            if not os.path.isabs(ip):
                ip = os.path.normpath(os.path.join(os.path.dirname(path), ip))
            add_file(scope, ip, "@-imported by CLAUDE.md")


def count_glob(pattern):
    return len(glob(pattern))


def mcp_servers():
    found = []  # (scope, name)
    proj = os.path.join(CWD, ".mcp.json")
    s = fsize(proj)
    if s:
        try:
            cfg = json.load(open(proj))
            found += [("project .mcp.json", n) for n in (cfg.get("mcpServers") or {})]
        except (ValueError, OSError):
            pass
    user = os.path.join(HOME, ".claude.json")
    if fsize(user):
        try:
            cfg = json.load(open(user))
            found += [("user ~/.claude.json", n) for n in (cfg.get("mcpServers") or {})]
            pcfg = (cfg.get("projects") or {}).get(CWD) or {}
            found += [("user (this project)", n) for n in (pcfg.get("mcpServers") or {})]
        except (ValueError, OSError):
            pass
    found += plugin_mcp_servers()
    return found


def plugin_mcp_servers():
    """Servers contributed by installed plugins.

    These are real standing context tax — the tool schemas load the same as any
    other server — but they live in each plugin's own .mcp.json rather than in
    the two config files above, so scanning only those reported zero on a
    machine that was actually carrying several.

    Read from installed_plugins.json, never by globbing the plugin cache: the
    cache also holds marketplace listings that are merely *available*, and
    counting those would inflate the number instead.
    """
    out = []
    reg = os.path.join(HOME, ".claude", "plugins", "installed_plugins.json")
    try:
        plugins = (json.load(open(reg)) or {}).get("plugins") or {}
    except (ValueError, OSError):
        return out
    for ref, installs in plugins.items():
        short = ref.split("@")[0]
        for inst in (installs or []):
            path = inst.get("installPath")
            if not path:
                continue
            try:
                cfg = json.load(open(os.path.join(path, ".mcp.json")))
            except (ValueError, OSError):
                continue
            out += [(f"plugin {short}", n) for n in (cfg.get("mcpServers") or {})]
    return out


def hook_count(path):
    try:
        cfg = json.load(open(path))
    except (ValueError, OSError):
        return 0
    return sum(len(v) for v in (cfg.get("hooks") or {}).values())


def main():
    print(f"TOKEN-COACH CONTEXT AUDIT · {CWD}")
    print("Fixed overhead loaded into EVERY session (re-sent every turn;")
    print("0.1x price when cache-warm, full price after every cache expiry)\n")

    # --- memory files (CLAUDE.md tier) ---
    for scope, p in (("project", os.path.join(CWD, "CLAUDE.md")),
                     ("project", os.path.join(CWD, "CLAUDE.local.md")),
                     ("user", os.path.join(HOME, ".claude", "CLAUDE.md"))):
        if add_file(scope, p, "loaded every session"):
            scan_imports(scope, p)

    # --- persistent memory dir ---
    munged = re.sub(r"[^A-Za-z0-9]", "-", CWD)
    memdir = os.path.join(HOME, ".claude", "projects", munged, "memory")
    add_file("memory", os.path.join(memdir, "MEMORY.md"), "memory index, loaded every session")
    mem_files = count_glob(os.path.join(memdir, "*.md"))
    if mem_files > 1:
        notes.append(f"{mem_files - 1} memory fact file(s) exist; recalled on demand (cheap).")

    if rows:
        print(f"  {'tokens':>8}  {'scope':<9} file")
        for scope, label, tokens, note in sorted(rows, key=lambda r: -r[2]):
            print(f"  {tokens:>8}  {scope:<9} {label}   [{note}]")
        total = sum(r[2] for r in rows)
        print(f"  {total:>8}  TOTAL estimated always-loaded file tokens")
    else:
        print("  no CLAUDE.md / memory files found (zero file overhead)")

    # --- MCP servers ---
    servers = mcp_servers()
    print(f"\nMCP SERVERS: {len(servers)} configured")
    for scope, name in servers:
        print(f"  - {name}  ({scope})")
    if servers:
        print("  every enabled server's tool definitions sit in context permanently")
        print("  (typically ~500-2,000 tokens PER TOOL) -> disable unused servers;")
        print("  run /context in a session for the exact live number")

    # --- hooks ---
    hooks = 0
    for p in (os.path.join(CWD, ".claude", "settings.json"),
              os.path.join(CWD, ".claude", "settings.local.json"),
              os.path.join(HOME, ".claude", "settings.json")):
        hooks += hook_count(p)
    if hooks:
        print(f"\nHOOKS: {hooks} configured (their output is injected into context when fired)")

    # --- commands / agents / skills metadata ---
    meta = []
    for scope, base in (("project", os.path.join(CWD, ".claude")),
                        ("user", os.path.join(HOME, ".claude"))):
        for kind in ("commands", "agents", "skills"):
            n = count_glob(os.path.join(base, kind, "*")) \
                + count_glob(os.path.join(base, kind, "*", "*.md")) if kind == "skills" \
                else count_glob(os.path.join(base, kind, "*.md"))
            if n:
                meta.append(f"{scope} {kind}: {n}")
    if meta:
        print("\nCOMMANDS/AGENTS/SKILLS: " + " · ".join(meta))
        print("  only name+description load up front (~30-60 tok each); bodies load on use")

    for n in notes:
        print(f"\nNOTE: {n}")

    print("\nRULES OF THUMB")
    print("  * CLAUDE.md budget ~200 lines (Anthropic's stated aim). Procedures -> a skill")
    print("    (skills load only when used; CLAUDE.md is paid every session).")
    print("  * MCP tool definitions are DEFERRED: names load, full schemas")
    print("    only on first use. An unused server is cheap now; run /context.")
    print("  * /context = live breakdown · /usage = session spend + cache stats")


if __name__ == "__main__":
    main()
