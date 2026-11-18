#!/usr/bin/env python3
"""token-coach memory audit — what your agent remembers, what it costs, and
whether it's portable across tools.

Scans every memory tier reachable from this machine:
  * always-loaded instruction files (global + project CLAUDE.md and friends)
  * cross-tool instruction files (AGENTS.md, GEMINI.md, Cursor, Copilot, ...)
  * on-demand stores (per-project memory dirs, skills, handoff notes)
  * memory MCP servers (permanent tool-definition tax)
  * token-coach's own supermemory

Reports cost tier by tier, flags duplication/drift between tools, and reports
cross-tool portability. Token estimates use ~4 chars/token.

Entirely local. No network.
"""
import json
import os
import re
from glob import glob

HOME = os.path.expanduser("~")
CWD = os.getcwd()
TC = os.path.join(HOME, ".claude", "token-coach")

# file -> (tool, cross-tool standard?)
INSTRUCTION_FILES = [
    ("CLAUDE.md", "Claude Code", False),
    ("CLAUDE.local.md", "Claude Code (local)", False),
    ("AGENTS.md", "AGENTS.md standard (Codex/Cursor/Copilot/Claude-fallback)", True),
    ("GEMINI.md", "Gemini CLI", False),
    (".windsurfrules", "Windsurf", False),
    (".clinerules", "Cline", False),
    (".github/copilot-instructions.md", "GitHub Copilot", False),
]
MEMORY_HINTS = ("memory", "mem0", "supermemory", "openmemory", "knowledge", "recall", "zep")


def est(nbytes):
    return max(1, nbytes // 4)


def size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def read(path, limit=200_000):
    try:
        with open(path, errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def tilde(p):
    return p.replace(HOME, "~")


def norm_words(text):
    return set(re.findall(r"[a-z0-9]{4,}", text.lower()))


def overlap(a, b):
    wa, wb = norm_words(a), norm_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def main():
    print(f"TOKEN-COACH MEMORY AUDIT · {CWD}")
    print("Tier 1 = paid every session · Tier 2 = paid only when used\n")

    # ---------- tier 1: always-loaded ----------
    always = []
    for name, tool, portable in INSTRUCTION_FILES:
        for scope, base in (("global", os.path.join(HOME, ".claude")), ("project", CWD)):
            p = os.path.join(base, name)
            s = size(p)
            if s is not None:
                always.append((scope, name, tool, portable, p, est(s)))
    munged = re.sub(r"[^A-Za-z0-9]", "-", CWD)
    memdir = os.path.join(HOME, ".claude", "projects", munged, "memory")
    idx = os.path.join(memdir, "MEMORY.md")
    if size(idx) is not None:
        always.append(("project", "MEMORY.md", "Claude Code memory index", False, idx, est(size(idx))))

    print("TIER 1 — ALWAYS LOADED (re-sent every turn; 0.1x when cache-warm, full price when cold)")
    if always:
        print(f"  {'~tokens':>8}  {'scope':<8} {'file':<34} tool")
        for scope, name, tool, portable, p, t in sorted(always, key=lambda r: -r[5]):
            print(f"  {t:>8}  {scope:<8} {name:<34} {tool}")
        tot = sum(r[5] for r in always)
        n_sessions = 20
        print(f"  {tot:>8}  TOTAL always-loaded")
        print(f"           ≈ {tot * n_sessions // 1000}k prompt tokens across {n_sessions} sessions "
              f"before a single turn of work")
    else:
        print("  (none — no instruction files found; Claude starts cold every session)")

    # ---------- drift between tools ----------
    print("\nCROSS-TOOL PORTABILITY")
    present = {}
    for name, tool, portable in INSTRUCTION_FILES:
        p = os.path.join(CWD, name)
        if size(p) is not None:
            present[name] = (p, tool, portable)
    claude_p = present.get("CLAUDE.md")
    agents_p = present.get("AGENTS.md")
    if not present:
        print("  No instruction files in this project — nothing to share across tools.")
        print("  Cheapest fix: one AGENTS.md. It's the Linux Foundation cross-tool standard,")
        print("  and Claude Code reads it as a fallback when no CLAUDE.md exists — so a single")
        print("  file serves Claude Code, Codex, Cursor and Copilot at zero extra context cost.")
    else:
        for name, (p, tool, portable) in sorted(present.items()):
            mark = "portable" if portable else "single-tool"
            print(f"  {name:<34} {mark:<12} {tool}")
        if claude_p and agents_p:
            a, b = read(claude_p[0]), read(agents_p[0])
            same_inode = False
            try:
                same_inode = os.path.samefile(claude_p[0], agents_p[0])
            except OSError:
                pass
            ov = overlap(a, b)
            if same_inode:
                print("  ✔ CLAUDE.md and AGENTS.md are the same file (symlink/hardlink) — no drift possible.")
            elif ov > 0.75:
                print(f"  ⚠ CLAUDE.md and AGENTS.md are ~{ov*100:.0f}% duplicated AND loaded together —")
                print("    you pay for both every session, and they will drift apart. Keep ONE and")
                print("    symlink the other: ln -sf AGENTS.md CLAUDE.md")
            else:
                print(f"  ⚠ CLAUDE.md and AGENTS.md differ (~{ov*100:.0f}% shared) — tools are getting")
                print("    different instructions. Reconcile them or tools will behave inconsistently.")
        elif claude_p and not agents_p:
            print("  ○ No AGENTS.md — Codex/Cursor/Copilot get nothing from this project.")
            print("    Zero-cost fix if you use other tools: ln -sf CLAUDE.md AGENTS.md")
        elif agents_p and not claude_p:
            print("  ✔ AGENTS.md only — Claude Code reads it as fallback. Maximum portability,")
            print("    single source of truth, nothing duplicated.")

    # ---------- tier 2: on-demand ----------
    print("\nTIER 2 — ON DEMAND (near-zero idle cost; paid only when opened)")
    rows = []
    mem_files = [f for f in glob(os.path.join(memdir, "*.md"))
                 if os.path.basename(f) != "MEMORY.md"]
    if mem_files:
        tot = sum(est(size(f) or 0) for f in mem_files)
        rows.append((f"{len(mem_files)} fact file(s)", tilde(memdir), tot,
                     "recalled by relevance; index is Tier 1"))
    for pattern, label in ((os.path.join(CWD, "HANDOFF.md"), "handoff note"),
                           (os.path.join(CWD, "STATE.md"), "state note"),
                           (os.path.join(CWD, "ARCHITECTURE.md"), "architecture digest")):
        s = size(pattern)
        if s is not None:
            rows.append((label, tilde(pattern), est(s), "read on request"))
    for scope, base in (("project", os.path.join(CWD, ".claude")), ("user", os.path.join(HOME, ".claude"))):
        sk = glob(os.path.join(base, "skills", "*", "SKILL.md"))
        if sk:
            body = sum(est(size(f) or 0) for f in sk)
            rows.append((f"{len(sk)} {scope} skill(s)", tilde(os.path.join(base, "skills")),
                         body, "~40 tok/skill idle; body loads on trigger"))
    if size(os.path.join(TC, "profile.md")) is not None:
        rows.append(("token-coach profile", tilde(os.path.join(TC, "profile.md")),
                     est(size(os.path.join(TC, "profile.md"))), "cross-project; read on request"))
    if rows:
        print(f"  {'~tokens':>8}  {'what':<24} where")
        for what, where, t, note in sorted(rows, key=lambda r: -r[2]):
            print(f"  {t:>8}  {what:<24} {where}")
            print(f"  {'':>8}  {'':<24} └─ {note}")
    else:
        print("  (nothing on-demand — everything you've written is in Tier 1, paid every session)")

    # ---------- memory MCP servers ----------
    print("\nMEMORY MCP SERVERS (permanent tool-definition tax, every session)")
    found = []
    for label, path in (("project .mcp.json", os.path.join(CWD, ".mcp.json")),
                        ("user ~/.claude.json", os.path.join(HOME, ".claude.json"))):
        try:
            cfg = json.load(open(path))
        except (OSError, ValueError):
            continue
        servers = dict(cfg.get("mcpServers") or {})
        if label.startswith("user"):
            servers.update(((cfg.get("projects") or {}).get(CWD) or {}).get("mcpServers") or {})
        for n, spec in servers.items():
            blob = (n + " " + json.dumps(spec)).lower()
            if any(h in blob for h in MEMORY_HINTS):
                found.append((label, n))
    if found:
        for label, n in found:
            print(f"  - {n}  ({label})")
        print("  Each exposes tools whose definitions sit in context permanently")
        print("  (~500-1,500 tokens per tool). Worth it ONLY if you actually retrieve")
        print("  across tools/sessions often enough to beat that standing cost —")
        print("  run /context for the exact live number.")
    else:
        print("  none detected — no standing memory-tool tax")
        print("  (file-based memory costs nothing when not being read; an MCP memory")
        print("   server buys semantic + cross-tool recall at a permanent context price)")

    # ---------- supermemory ----------
    print("\nTOKEN-COACH SUPERMEMORY  " + tilde(TC))
    if os.path.isdir(TC):
        for f in ("profile.md", "history.jsonl", "config.json"):
            p = os.path.join(TC, f)
            s = size(p)
            print(f"  {'✔' if s is not None else '○'} {f:<16} " +
                  (f"{s:,} bytes" if s is not None else "not created yet"))
        print("  Usage-pattern memory (habits, cost history) — shared across every project")
        print("  on this machine. Not knowledge memory: it holds how you work, not what you know.")
    else:
        print("  not created yet — appears after the first session ends (SessionEnd hook)")

    print("\nDECIDING WHERE KNOWLEDGE BELONGS")
    print("  constraint / command / convention, needed every session -> Tier 1 (keep it tiny)")
    print("  procedure or how-to                                     -> skill (Tier 2)")
    print("  task state you'll resume                                -> HANDOFF.md (Tier 2)")
    print("  facts about you/the project, recalled by relevance      -> memory dir (Tier 2)")
    print("  same context needed in Codex/Cursor/Copilot too         -> AGENTS.md (free portability)")
    print("  semantic recall across many tools + machines            -> memory MCP server (pays a tax)")
    print("\n  /context = live truth for Tier 1 + MCP · /token-coach:cto what's loaded = full fixed overhead")


if __name__ == "__main__":
    main()
