#!/usr/bin/env python3
"""CTO connections map — everything this session can reach, drawn.

Scans locally: MCP servers, hooks, installed plugins, git remotes and auth,
CLIs on PATH, API credentials (names only — never values), skills, and the
memory tiers. Renders a self-contained HTML infographic.

The rendering is deterministic: the model never sees the scan and never writes
the markup, so the visual costs zero context tokens no matter how often it runs.

Usage: connections.py [--html PATH] [--json]
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HOME = os.path.expanduser("~")
CWD = os.getcwd()
# credential env vars: we report PRESENCE and NAME, never the value
KEY_PAT = re.compile(r"(API_KEY|_TOKEN|SECRET|CREDENTIAL|_PAT)$", re.I)
CLIS = ["claude", "git", "gh", "python3", "node", "npm", "docker", "psql", "aws", "kubectl"]


def sh(args, timeout=6, first=False):
    """Run a command (an argument list, never a shell string: the project path
    is user-controlled), stdout and stderr together. → text, or None on error."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    out = (r.stdout + r.stderr).strip()
    return out.splitlines()[0] if first and out else out


def jload(p, d=None):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return d if d is not None else {}


def scan():
    out = {"cwd": CWD, "mcp": [], "hooks": [], "plugins": [], "git": {},
           "clis": [], "creds": [], "skills": [], "memory": [], "warnings": []}

    # ---- MCP servers (project + user scope) ----
    seen = set()
    for label, path, key in (("project", os.path.join(CWD, ".mcp.json"), None),
                             ("user", os.path.join(HOME, ".claude.json"), None)):
        cfg = jload(path)
        servers = dict(cfg.get("mcpServers") or {})
        if label == "user":
            servers.update(((cfg.get("projects") or {}).get(CWD) or {}).get("mcpServers") or {})
        for name, spec in servers.items():
            if name in seen:
                continue
            seen.add(name)
            spec = spec if isinstance(spec, dict) else {}
            transport = spec.get("type") or ("stdio" if spec.get("command") else "?")
            url = spec.get("url") or spec.get("command") or ""
            # flag plaintext secrets without ever echoing them
            blob = json.dumps(spec)
            inline_secret = bool(re.search(r'"(api[_-]?key|token|secret|authorization)"\s*:\s*"[^"]{8,}"',
                                           blob, re.I)) or bool(
                re.search(r'X-Goog-Api-Key|Bearer\s+\S{12,}', blob, re.I))
            out["mcp"].append({"name": name, "scope": label, "transport": transport,
                               "target": (url[:60] if isinstance(url, str) else ""),
                               "inline_secret": inline_secret})
            if inline_secret:
                out["warnings"].append(f"MCP '{name}' stores a credential inline in plaintext config")

    # ---- hooks ----
    hook_files = [("user", os.path.join(HOME, ".claude", "settings.json")),
                  ("project", os.path.join(CWD, ".claude", "settings.json")),
                  ("local", os.path.join(CWD, ".claude", "settings.local.json"))]
    # Plugin hooks live in the plugin's own hooks.json. Scan ONLY the installed
    # version — the cache keeps every past version, and globbing it would report
    # each hook once per release.
    for full, entries in (jload(os.path.join(HOME, ".claude", "plugins",
                                             "installed_plugins.json")).get("plugins") or {}).items():
        for e in (entries or []):
            hp = os.path.join(e.get("installPath") or "", "hooks", "hooks.json")
            if os.path.isfile(hp):
                hook_files.append((full.split("@")[0], hp))
    for label, path in hook_files:
        for event, entries in (jload(path).get("hooks") or {}).items():
            for entry in entries or []:
                for h in (entry.get("hooks") or []):
                    cmd = (h.get("command") or "")
                    owner = ("CTO" if "token-coach" in cmd or "token_coach" in cmd
                             or "token-coach" in path else "other")
                    # the script name is more useful than the interpreter; ignore
                    # redirections and shell noise (2>/dev/null, ; exit 0, ...)
                    parts = [p.strip("'\";") for p in cmd.split()
                             if p.strip("'\";") and not p.startswith(("2>", ">", "1>", "&"))
                             and "/dev/null" not in p]
                    name = next((os.path.basename(p) for p in parts
                                 if p.endswith((".py", ".sh", ".js"))),
                                os.path.basename(parts[0]) if parts else "?")
                    out["hooks"].append({"event": event, "scope": label, "owner": owner,
                                         "cmd": name})

    # ---- plugins ----
    inst = jload(os.path.join(HOME, ".claude", "plugins", "installed_plugins.json")).get("plugins") or {}
    for full, entries in inst.items():
        e = (entries or [{}])[0]
        out["plugins"].append({"name": full.split("@")[0], "market": full.split("@")[-1],
                               "version": e.get("version", "?"), "scope": e.get("scope", "?")})

    # ---- git + github ----
    remote = sh(["git", "-C", CWD, "remote", "-v"], first=True)
    if remote:
        m = re.search(r"(https://\S+|git@\S+)", remote)
        out["git"]["remote"] = m.group(1).replace(".git", "") if m else remote[:60]
        out["git"]["branch"] = sh(["git", "-C", CWD, "rev-parse", "--abbrev-ref", "HEAD"]) or "?"
        st = sh(["git", "-C", CWD, "status", "--porcelain"])
        out["git"]["dirty"] = len([l for l in (st or "").splitlines() if l.strip()])
    gh = sh(["gh", "auth", "status"])
    if gh and "Logged in" in gh:
        m = re.search(r"account (\S+)", gh)
        out["git"]["gh_user"] = m.group(1) if m else "authenticated"
        sc = re.search(r"Token scopes:\s*(.+)", gh)
        out["git"]["gh_scopes"] = sc.group(1).strip() if sc else ""

    # ---- CLIs ----
    for c in CLIS:
        p = shutil.which(c)
        if p:
            v = sh([p, "--version"], first=True)
            out["clis"].append({"name": c, "version": (v or "")[:34]})

    # ---- credentials present (NAMES ONLY) ----
    for k in sorted(os.environ):
        if KEY_PAT.search(k):
            out["creds"].append({"name": k, "set": True})

    # ---- skills ----
    for scope, base in (("user", os.path.join(HOME, ".claude")), ("project", os.path.join(CWD, ".claude"))):
        for s in glob.glob(os.path.join(base, "skills", "*", "SKILL.md")):
            out["skills"].append({"name": os.path.basename(os.path.dirname(s)), "scope": scope})
    for s in glob.glob(os.path.join(HOME, ".claude", "plugins", "cache", "*", "*", "*",
                                    "skills", "*", "SKILL.md")):
        out["skills"].append({"name": os.path.basename(os.path.dirname(s)), "scope": "plugin"})

    # ---- memory tiers ----
    munged = re.sub(r"[^A-Za-z0-9]", "-", CWD)
    memdir = os.path.join(HOME, ".claude", "projects", munged, "memory")
    for label, path, tier in (
            ("global CLAUDE.md", os.path.join(HOME, ".claude", "CLAUDE.md"), 1),
            ("project CLAUDE.md", os.path.join(CWD, "CLAUDE.md"), 1),
            ("AGENTS.md", os.path.join(CWD, "AGENTS.md"), 1),
            ("MEMORY.md index", os.path.join(memdir, "MEMORY.md"), 1),
            ("HANDOFF.md", os.path.join(CWD, "HANDOFF.md"), 2)):
        try:
            sz = os.path.getsize(path)
            out["memory"].append({"name": label, "tier": tier, "tokens": max(1, sz // 4)})
        except OSError:
            pass
    facts = [f for f in glob.glob(os.path.join(memdir, "*.md")) if not f.endswith("MEMORY.md")]
    if facts:
        out["memory"].append({"name": f"{len(facts)} memory facts", "tier": 2,
                              "tokens": sum(max(1, os.path.getsize(f) // 4) for f in facts)})
    return out


# ------------------------------------------------------------------ rendering
GLYPH = {  # simple geometric marks — no trademarked artwork
    "mcp": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3" fill="var(--bg)"/>',
    "hook": '<path d="M8 4v9a4 4 0 0 0 8 0"/>',
    "plugin": '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 2v3M15 2v3"/>',
    "git": '<circle cx="7" cy="6" r="2.5"/><circle cx="7" cy="18" r="2.5"/><circle cx="17" cy="12" r="2.5"/><path d="M7 8.5v7M9.4 17l5.2-3.6"/>',
    "cli": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10l3 2.5L7 15M12.5 15H17"/>',
    "cred": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "skill": '<path d="M12 3l2.6 5.6 6 .8-4.4 4.2 1.1 6L12 16.8 6.7 19.6l1.1-6L3.4 9.4l6-.8z"/>',
    "mem": '<path d="M12 4c-3 0-5 2-5 4.5 0 1 .3 1.8.9 2.5-.9.8-1.4 1.9-1.4 3C6.5 16.8 9 19 12 19s5.5-2.2 5.5-5c0-1.1-.5-2.2-1.4-3 .6-.7.9-1.5.9-2.5C17 6 15 4 12 4z"/><path d="M12 4v15"/>',
}


def svg(glyph, cls=""):
    return (f'<svg class="ic {cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{GLYPH[glyph]}</svg>')


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def mark_svg(size=44, pct=32.0):
    """The mark, generated by the same function that makes every other copy —
    never a hand-drawn duplicate that can drift."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from mark import svg as _svg
        return _svg(size, pct=pct)
    except Exception:
        return ""


def render(d):
    # entities keep the output readable regardless of charset declaration
    MD, MID = "&mdash;", "&middot;"
    # needle reflects the standing tool tax: more always-on surface, higher reading
    mark_pct = min(95.0, 12.0 + len(d["mcp"]) * 22.0 + len(d["hooks"]) * 4.0)
    def cards(items, glyph, fmt, empty="none"):
        if not items:
            return f'<p class="empty">{empty}</p>'
        return '<div class="chips">' + "".join(
            f'<span class="chip">{svg(glyph)}<b>{esc(fmt(i)[0])}</b>'
            f'<i>{esc(fmt(i)[1])}</i></span>' for i in items) + "</div>"

    tier1 = [m for m in d["memory"] if m["tier"] == 1]
    tier2 = [m for m in d["memory"] if m["tier"] == 2]
    t1 = sum(m["tokens"] for m in tier1)
    t2 = sum(m["tokens"] for m in tier2)
    cto_hooks = len([h for h in d["hooks"] if h["owner"] == "CTO"])

    warn_html = ""
    if d["warnings"]:
        warn_html = ('<div class="warn"><b>Needs attention</b><ul>' +
                     "".join(f"<li>{esc(w)}</li>" for w in d["warnings"]) + "</ul></div>")

    return f"""<title>CTO — session connections</title>
<style>
:root{{--bg:#eef1f4;--surf:#f119;--surf:#f8fafb;--surf2:#e2e7ec;--ink:#161c23;--soft:#57636f;
--faint:#8b96a2;--line:#ccd5dd;--cop:#a9572f;--ver:#2f6f5e;--bra:#96721f;--red:#a3402f;
--mono:ui-monospace,"SF Mono",Menlo,monospace;--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0e131a;--surf:#151c24;--surf2:#1d2731;--ink:#dde4eb;
--soft:#93a0ad;--faint:#6a7783;--line:#26313c;--cop:#d9885a;--ver:#59a691;--bra:#c79f52;--red:#e0806a;}}}}
:root[data-theme="dark"]{{--bg:#0e131a;--surf:#151c24;--surf2:#1d2731;--ink:#dde4eb;--soft:#93a0ad;
--faint:#6a7783;--line:#26313c;--cop:#d9885a;--ver:#59a691;--bra:#c79f52;--red:#e0806a;}}
:root[data-theme="light"]{{--bg:#eef1f4;--surf:#f8fafb;--surf2:#e2e7ec;--ink:#161c23;--soft:#57636f;
--faint:#8b96a2;--line:#ccd5dd;--cop:#a9572f;--ver:#2f6f5e;--bra:#96721f;--red:#a3402f;}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);line-height:1.5}}
.wrap{{max-width:940px;margin:0 auto;padding:clamp(1.2rem,1rem+2vw,2.6rem) 1.2rem 4rem;
display:flex;flex-direction:column;gap:1.8rem}}
h1{{font-family:var(--mono);font-size:clamp(1.3rem,1rem+2vw,2rem);margin:0;letter-spacing:-.02em}}
.eye{{font-family:var(--mono);font-size:.66rem;letter-spacing:.18em;text-transform:uppercase;color:var(--cop)}}
.masthead{{display:flex;align-items:flex-start;gap:1rem}}
.masthead .logo{{flex:none;line-height:0;padding-top:.15rem}}
.masthead .titles{{display:flex;flex-direction:column;gap:.4rem;min-width:0}}
@media(max-width:520px){{.masthead{{gap:.75rem}}.masthead .logo svg{{width:34px;height:34px}}}}
.sub{{margin:0;color:var(--soft);font-size:.9rem}}
.hub{{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:1px;
background:var(--line);border:1px solid var(--line);border-radius:4px;overflow:hidden}}
.node{{background:var(--surf);padding:.85rem .9rem;display:flex;flex-direction:column;gap:.3rem}}
.node .top{{display:flex;align-items:center;gap:.45rem}}
.node b{{font-family:var(--mono);font-size:1.5rem;font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.node span{{font-family:var(--mono);font-size:.6rem;letter-spacing:.12em;text-transform:uppercase;color:var(--faint)}}
.ic{{width:17px;height:17px;flex:none}}
section{{display:flex;flex-direction:column;gap:.7rem}}
h2{{font-family:var(--mono);font-size:.68rem;letter-spacing:.16em;text-transform:uppercase;color:var(--soft);
margin:0;padding-bottom:.5rem;border-bottom:1px solid var(--line);display:flex;justify-content:space-between}}
h2 em{{font-style:normal;font-family:var(--sans);text-transform:none;letter-spacing:0;color:var(--faint);font-size:.78rem}}
.chips{{display:flex;flex-wrap:wrap;gap:.4rem}}
.chip{{display:inline-flex;align-items:center;gap:.4rem;background:var(--surf);border:1px solid var(--line);
border-radius:3px;padding:.32rem .55rem;font-size:.78rem}}
.chip b{{font-family:var(--mono);font-weight:600}}
.chip i{{font-style:normal;color:var(--faint);font-size:.72rem;font-family:var(--mono)}}
.chip.cto{{border-color:color-mix(in srgb,var(--ver) 45%,var(--line));background:color-mix(in srgb,var(--ver) 8%,var(--surf))}}
.chip.alert{{border-color:color-mix(in srgb,var(--red) 50%,var(--line));background:color-mix(in srgb,var(--red) 8%,var(--surf))}}
.empty{{margin:0;color:var(--faint);font-size:.82rem;font-family:var(--mono)}}
.tiers{{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line);border:1px solid var(--line);
border-radius:4px;overflow:hidden}}
.tier{{background:var(--surf);padding:.9rem 1rem;display:flex;flex-direction:column;gap:.5rem}}
.tier .hd{{display:flex;align-items:baseline;justify-content:space-between}}
.tier .hd b{{font-family:var(--mono);font-size:.78rem}}
.tier .hd u{{text-decoration:none;font-family:var(--mono);font-size:1.15rem;font-variant-numeric:tabular-nums}}
.tier small{{color:var(--faint);font-size:.72rem}}
.bar{{height:6px;border-radius:3px;background:var(--surf2);overflow:hidden}}
.bar i{{display:block;height:100%;border-radius:3px}}
.t1 .bar i{{background:var(--cop)}} .t2 .bar i{{background:var(--ver)}}
.row{{display:flex;justify-content:space-between;font-family:var(--mono);font-size:.72rem;color:var(--soft)}}
.warn{{border-left:3px solid var(--red);background:var(--surf);padding:.8rem 1rem;border-radius:0 3px 3px 0}}
.warn b{{font-family:var(--mono);font-size:.78rem;color:var(--red)}}
.warn ul{{margin:.4rem 0 0;padding-left:1.1rem;font-size:.84rem;color:var(--soft)}}
footer{{font-family:var(--mono);font-size:.66rem;color:var(--faint);border-top:1px solid var(--line);padding-top:.9rem}}
@media(max-width:520px){{.tiers{{grid-template-columns:1fr}}}}
</style>
<div class="wrap">
<header class="masthead">
<div class="logo">{mark_svg(44, pct=mark_pct)}</div>
<div class="titles">
<div class="eye">CTO &middot; Token Coach</div>
<h1>Session connections</h1>
<p class="sub">Everything this session can reach, scanned locally in <code>{esc(os.path.basename(d['cwd']))}</code>.
Credentials are shown by name only &mdash; no values are ever read or displayed.</p>
</div>
</header>

<div class="hub">
<div class="node"><div class="top">{svg('mcp')}<span>MCP servers</span></div><b>{len(d['mcp'])}</b></div>
<div class="node"><div class="top">{svg('hook')}<span>Hooks</span></div><b>{len(d['hooks'])}</b></div>
<div class="node"><div class="top">{svg('plugin')}<span>Plugins</span></div><b>{len(d['plugins'])}</b></div>
<div class="node"><div class="top">{svg('cli')}<span>CLIs</span></div><b>{len(d['clis'])}</b></div>
<div class="node"><div class="top">{svg('skill')}<span>Skills</span></div><b>{len(d['skills'])}</b></div>
<div class="node"><div class="top">{svg('cred')}<span>Credentials</span></div><b>{len(d['creds'])}</b></div>
</div>

{warn_html}

<section><h2>MCP servers <em>tool definitions sit in context every turn</em></h2>
{cards(d['mcp'], 'mcp', lambda i: (i['name'], f"{i['scope']} / {i['transport']}" + (" / inline secret" if i['inline_secret'] else "")), 'none configured &mdash; zero standing tool tax')}
</section>

<section><h2>Hooks <em>run automatically each session</em></h2>
{'<div class="chips">' + ''.join(f'<span class="chip {"cto" if h["owner"]=="CTO" else ""}">{svg("hook")}<b>{esc(h["event"])}</b><i>{esc(h["cmd"])}</i></span>' for h in d['hooks']) + '</div>' if d['hooks'] else '<p class="empty">none</p>'}
</section>

<section><h2>Version control <em>where work lands</em></h2>
{'<div class="chips">' + ''.join(f'<span class="chip">{svg("git")}<b>{esc(k)}</b><i>{esc(v)}</i></span>' for k, v in d['git'].items()) + '</div>' if d['git'] else '<p class="empty">not a git repository</p>'}
</section>

<section><h2>Command line <em>available to Bash</em></h2>
{cards(d['clis'], 'cli', lambda i: (i['name'], i['version']))}
</section>

<section><h2>Credentials in environment <em>names only, never values</em></h2>
{cards(d['creds'], 'cred', lambda i: (i['name'], 'set'), 'none in this shell')}
</section>

<section><h2>Memory map <em>where knowledge lives, and what it costs</em></h2>
<div class="tiers">
<div class="tier t1"><div class="hd"><b>TIER 1 &mdash; always loaded</b><u>{t1:,}</u></div>
<div class="bar"><i style="width:{min(100, t1/max(1,t1+t2)*100):.0f}%"></i></div>
<small>Re-sent on every turn. 0.1x when cache-warm, full price on a cold start.</small>
{''.join(f'<div class="row"><span>{esc(m["name"])}</span><span>{m["tokens"]:,}</span></div>' for m in tier1) or '<div class="row"><span>nothing</span><span>0</span></div>'}
</div>
<div class="tier t2"><div class="hd"><b>TIER 2 &mdash; on demand</b><u>{t2:,}</u></div>
<div class="bar"><i style="width:{min(100, t2/max(1,t1+t2)*100):.0f}%"></i></div>
<small>Costs nothing until opened. Where knowledge should live by default.</small>
{''.join(f'<div class="row"><span>{esc(m["name"])}</span><span>{m["tokens"]:,}</span></div>' for m in tier2) or '<div class="row"><span>nothing</span><span>0</span></div>'}
</div>
</div>
</section>

<footer>CTO &middot; {len(d['mcp'])} MCP &middot; {cto_hooks} CTO hooks &middot; scanned locally &middot; nothing transmitted</footer>
</div>"""


def main():
    d = scan()
    if "--json" in sys.argv:
        print(json.dumps(d, indent=1))
        return
    path = None
    if "--html" in sys.argv:
        i = sys.argv.index("--html")
        path = sys.argv[i + 1] if i + 1 < len(sys.argv) else "cto-connections.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(render(d))

    # terminal summary
    print(f"CTO CONNECTIONS · {d['cwd']}")
    print(f"  MCP servers {len(d['mcp'])} · hooks {len(d['hooks'])} · plugins {len(d['plugins'])} "
          f"· CLIs {len(d['clis'])} · skills {len(d['skills'])} · creds {len(d['creds'])}")
    for m in d["mcp"]:
        print(f"  MCP  {m['name']:<14} {m['scope']:<8} {m['transport']}"
              + ("  [inline secret]" if m["inline_secret"] else ""))
    for h in d["hooks"]:
        print(f"  HOOK {h['event']:<18} {h['cmd']}  ({h['owner']})")
    if d["git"].get("remote"):
        print(f"  GIT  {d['git']['remote']} @ {d['git'].get('branch','?')}"
              + (f"  ({d['git']['dirty']} uncommitted)" if d["git"].get("dirty") else ""))
    elif d["git"]:
        print("  GIT  cwd is not a git repository")
    if d["git"].get("gh_user"):
        print(f"  GH   authenticated as {d['git']['gh_user']}")
    t1 = sum(m["tokens"] for m in d["memory"] if m["tier"] == 1)
    t2 = sum(m["tokens"] for m in d["memory"] if m["tier"] == 2)
    print(f"  MEM  tier1 {t1:,} tok always-loaded · tier2 {t2:,} tok on-demand")
    for w in d["warnings"]:
        print(f"  !!   {w}")
    if path:
        print(f"\n  infographic written: {path}")


if __name__ == "__main__":
    main()
