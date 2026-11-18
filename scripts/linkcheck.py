#!/usr/bin/env python3
"""Are our citations still real?

The knowledge graph's only asset is that its claims are checkable. A citation
that 404s, or silently redirects somewhere else, quietly turns a verifiable
corpus into an unverifiable one — and you find out when a customer clicks.

This is the only part of CTO that touches the network, so it is a separate
script that writes a cache. selfcheck reads the cache and never dials out.

Three distinctions it refuses to blur:
  * 403/429 is a bot block, not a dead link. Medium and microsoft.com both
    refuse HEAD from scripts; reporting those as broken is crying wolf.
  * A redirect is not a failure, it is a MIGRATION — the URL still works but
    the canonical address changed, which is exactly what happened when the
    Anthropic docs moved to code.claude.com and platform.claude.com.
  * Every link failing at once means the machine is offline, not that the
    internet deleted our sources.

  linkcheck.py [--json] [--timeout 12]
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
CACHE = os.path.join(BASE, "link_check.json")
SKILL = os.path.join(HERE, "..", "skills", "token-optimization")
UA = "Mozilla/5.0 (compatible; token-coach linkcheck)"

OK, MOVED, DEAD, BLOCKED, UNREACHABLE = "ok", "moved", "dead", "blocked", "unreachable"

# Sources that are dead and that we have decided to keep anyway, because the
# card they support was written when they were live and deleting the citation
# would hide where the claim came from. Acknowledged here so the check reports
# them without failing — a red light that can never go green is a red light
# people learn to ignore, and then it misses the one that matters.
#
# Adding a URL here is a deliberate act: it says "we know, and we are keeping
# the claim anyway". Anything NOT in this list that dies is a real failure.
KNOWN_DEAD = {
    "https://devtools.shingoirie.com/blog/en/claude-code-router-model-switching-guide/":
        "404 since 2026-09-12; cited by learned.md's router card, which has two "
        "other live sources",
}


def sources():
    """→ {url: [where it is cited]}"""
    out = {}
    graph = os.path.join(SKILL, "knowledge", "graph.json")
    try:
        with open(graph, encoding="utf-8") as f:
            for n in (json.load(f).get("nodes") or []):
                u = (n.get("source") or {}).get("url")
                if u:
                    out.setdefault(u, []).append(f"graph:{n['id']}")
    except (OSError, ValueError):
        pass
    refs = os.path.join(SKILL, "references")
    try:
        names = os.listdir(refs)
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".md"):
            continue
        try:
            body = open(os.path.join(refs, name), encoding="utf-8").read()
        except OSError:
            continue
        for u in re.findall(r"https?://[^\s)\]>\"'`]+", body):
            out.setdefault(u.rstrip(".,;"), []).append(f"ref:{name}")
    return out


def probe(url, timeout):
    """HEAD, falling back to GET where a server refuses HEAD."""
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                final = r.geturl()
                # Ignore trailing-slash-only differences; they are not migrations.
                same = final.rstrip("/") == url.rstrip("/")
                return (OK if same else MOVED), r.status, final
        except urllib.error.HTTPError as e:
            if e.code in (403, 405, 429) and method == "HEAD":
                continue                      # try GET before judging
            if e.code in (403, 429):
                return BLOCKED, e.code, url   # bot protection, not a dead link
            if e.code in (404, 410):
                return DEAD, e.code, url
            return BLOCKED, e.code, url       # 5xx etc: suspect, never "dead"
        except Exception as e:
            return UNREACHABLE, 0, str(e)[:60]
    return BLOCKED, 0, url


def run(timeout=12):
    cited = sources()
    urls = sorted(cited)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda u: probe(u, timeout), urls))

    rows = []
    for url, (status, code, final) in zip(urls, results):
        rows.append({"url": url, "status": status, "code": code,
                     "final": final, "cited_by": cited[url]})

    for r in rows:
        if r["status"] == DEAD and r["url"] in KNOWN_DEAD:
            r["status"] = "known-dead"
            r["note"] = KNOWN_DEAD[r["url"]]

    offline = all(r["status"] == UNREACHABLE for r in rows) and bool(rows)
    payload = {"ts": time.time(), "checked": len(rows), "offline": offline,
               "counts": {s: sum(1 for r in rows if r["status"] == s)
                          for s in (OK, MOVED, DEAD, BLOCKED, UNREACHABLE,
                                    "known-dead")},
               "problems": [r for r in rows if r["status"] in (MOVED, DEAD)]}
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
    except OSError:
        pass
    return payload, rows


DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
GRN, AMB, RED = "\033[32m", "\033[33m", "\033[31m"
MARK = {OK: f"{GRN}●{RESET}", MOVED: f"{AMB}●{RESET}", DEAD: f"{RED}●{RESET}",
        BLOCKED: f"{DIM}○{RESET}", UNREACHABLE: f"{DIM}○{RESET}",
        "known-dead": f"{DIM}●{RESET}"}


def main():
    args = sys.argv[1:]
    timeout = 12
    if "--timeout" in args:
        try:
            timeout = int(args[args.index("--timeout") + 1])
        except (IndexError, ValueError):
            pass
    payload, rows = run(timeout)
    if "--json" in args:
        print(json.dumps(payload, indent=2))
        return 1 if payload["counts"][DEAD] else 0

    c = payload["counts"]
    print(f"\n  CTO LINK CHECK {DIM}· {payload['checked']} cited sources{RESET}\n")
    if payload["offline"]:
        print(f"  {DIM}Every request failed — this machine looks offline. "
              f"Not reporting the corpus as broken.{RESET}\n")
        return 0
    for r in sorted(rows, key=lambda r: (r["status"] != DEAD, r["status"] != MOVED)):
        if r["status"] in (OK, BLOCKED, UNREACHABLE):
            continue
        if r["status"] == "known-dead":
            print(f"  {MARK['known-dead']} KNOWN    {r['url']}")
            print(f"    {DIM}{r.get('note', '')}{RESET}")
            continue
        where = ", ".join(r["cited_by"][:3])
        print(f"  {MARK[r['status']]} {r['status'].upper():<8} {r['url']}")
        print(f"    {DIM}cited by {where}{RESET}")
        if r["status"] == MOVED:
            print(f"    {DIM}now at {r['final']}{RESET}")
    print(f"\n  {GRN}{c[OK]} ok{RESET} · {AMB}{c[MOVED]} moved{RESET} · "
          f"{RED}{c[DEAD]} dead{RESET} · {DIM}{c['known-dead']} known-dead · "
          f"{c[BLOCKED]} blocked {c[UNREACHABLE]} unreachable{RESET}")
    print(f"  {DIM}blocked = the server refuses scripted requests (bot "
          f"protection), not a broken link{RESET}\n")
    return 1 if c[DEAD] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"  link check unavailable ({e})")
        sys.exit(0)
