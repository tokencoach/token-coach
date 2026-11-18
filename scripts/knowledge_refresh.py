#!/usr/bin/env python3
"""token-coach knowledge refresh: the COLD-PATH, daily, self-updating layer.

Why this exists: the per-prompt nudge selection must stay deterministic and
zero-token (it runs in the hook, in the token path). But the corpus it reads
must NOT be a fixed hand-authored list. This job grows and refreshes that corpus
once a day, OUTSIDE any user session, so "live and updated daily" costs nothing
in the token path.

Split of labour, on purpose:
  * The MODEL step (proposing new nodes like `graphify-code` from new Anthropic
    docs + this machine's own transcripts) runs in a scheduled Claude session,
    NOT in this script. This script is pure, deterministic stdlib.
  * This script is the deterministic bookends around that model step:
      mine     read local transcripts -> a brief of uncaught, costly patterns
               (the input the scheduled model expands into candidate nodes)
      ingest   validate model-proposed candidates and merge survivors, adding
               the gates `add-node` does NOT enforce: a citation that RESOLVES,
               non-empty triggers, and a hold on unverified hard numbers
      reweight shell out to `knowledge.py learn` (ROI-graded outcomes -> weights)
      run      the full daily pipeline, guarded to once per day

Contract, not internals: merge and reweight shell out to knowledge.py's
documented CLI (`add-node`, `learn`), the same rule mcp_server.py holds to. This
file never imports knowledge.py's internals.

Nothing here transmits anything. Every read is this machine's own files; every
write is the LOCAL overlay (~/.claude/token-coach/knowledge_local.json), which
is never shipped. That overlay + the outcome weights are the moat.

    knowledge_refresh.py mine [--days N] [--json]
    knowledge_refresh.py ingest <candidates.json> [--apply] [--no-net]
    knowledge_refresh.py reweight
    knowledge_refresh.py run [--apply] [--candidates FILE] [--days N]
    knowledge_refresh.py --selftest
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
GRAPH_PATH = os.path.join(HERE, "..", "skills", "token-optimization", "knowledge", "graph.json")
LOCAL_NODES = os.path.join(BASE, "knowledge_local.json")
KNOWLEDGE_CLI = os.path.join(HERE, "knowledge.py")
STAMP = os.path.join(BASE, "refresh_last.txt")
PROJECTS = os.path.join(os.path.expanduser("~"), ".claude", "projects")

# add-node already enforces these; we re-list them so a candidate fails HERE with
# a clear reason instead of dying inside the merge call.
NODE_REQUIRED = ("id", "domain", "title", "summary", "fix", "effort", "min_stakes", "skip_when")
EFFORTS = ("trivial", "small", "medium", "large")
STAKES = ("throwaway", "standard", "crucial")

# The gates add-node does NOT enforce, and the whole reason a MODEL-authored node
# can be trusted: it must cite a primary doc that actually resolves.
CITATION_HOSTS = ("platform.claude.com", "docs.anthropic.com", "www.anthropic.com", "anthropic.com")
# A hard number with no citation is exactly the fake-competence pattern the
# product exists to not commit; such a candidate is held for review, not merged.
NUMBER_RE = re.compile(r"\b\d+(\.\d+)?\s*(%|x|k|m|tokens|\$)", re.I)


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------- existing corpus
def existing_ids_titles():
    ids, titles = set(), set()
    for src in (GRAPH_PATH, LOCAL_NODES):
        blob = jload(src, {})
        nodes = blob if isinstance(blob, list) else blob.get("nodes", [])
        for n in nodes if isinstance(nodes, list) else []:
            if n.get("id"):
                ids.add(str(n["id"]).lower())
            if n.get("title"):
                titles.add(_norm(n["title"]))
    return ids, titles


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


# --------------------------------------------------------------- citation resolve
def url_resolves(url, timeout=5):
    """True/False if reachable, None on network trouble (held, not rejected)."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "token-coach-refresh"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return 200 <= getattr(r, "status", 200) < 400
    except urllib.error.HTTPError as e:
        return 200 <= e.code < 400
    except Exception:
        return None


# --------------------------------------------------------------- validation
def validate_candidate(node, ids, titles, check_net=True):
    """Return (verdict, reasons). verdict in {'merge','hold','reject'}."""
    reasons = []
    if not isinstance(node, dict):
        return "reject", ["not a JSON object"]

    missing = [k for k in NODE_REQUIRED if not node.get(k)]
    if missing:
        reasons.append("missing required: " + ", ".join(missing))
    if node.get("effort") and node["effort"] not in EFFORTS:
        reasons.append(f"effort must be one of {', '.join(EFFORTS)}")
    if node.get("min_stakes") and node["min_stakes"] not in STAKES:
        reasons.append(f"min_stakes must be one of {', '.join(STAKES)}")

    trig = node.get("triggers") or {}
    if not (trig.get("intent") or trig.get("keywords")):
        reasons.append("empty triggers (would never surface)")

    nid = _norm(node.get("id", "")).replace(" ", "-")
    if node.get("id") and str(node["id"]).lower() in ids:
        reasons.append(f"duplicate id '{node['id']}'")
    if node.get("title") and _norm(node["title"]) in titles:
        reasons.append(f"near-duplicate title '{node['title']}'")

    if reasons:
        return "reject", reasons

    # Citation gate: the one thing that separates a trusted node from a hallucination.
    src = node.get("source") or {}
    url = src.get("url") if isinstance(src, dict) else None
    if not url or not re.match(r"^https?://", url):
        return "reject", ["no source.url (uncited techniques are never merged)"]
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url).lower()
    if not any(host == h or host.endswith("." + h) for h in CITATION_HOSTS):
        return "hold", [f"source not a primary doc host ({host}); needs review"]
    if check_net:
        ok = url_resolves(url)
        if ok is False:
            return "reject", [f"source.url does not resolve ({url})"]
        if ok is None:
            return "hold", ["could not verify source.url (network); held for review"]

    # Numeric-claim gate: a hard number is fine only if the node cites its basis.
    text = f"{node.get('summary','')} {node.get('fix','')}"
    if NUMBER_RE.search(text) and not node.get("ref"):
        return "hold", ["contains a hard number but no benchmark ref; held for review"]

    return "merge", ["ok"]


# --------------------------------------------------------------- merge (via CLI)
def merge_node(node):
    """Shell out to the documented `knowledge.py add-node` contract."""
    r = subprocess.run(
        [sys.executable, KNOWLEDGE_CLI, "add-node", json.dumps(node)],
        capture_output=True, text=True, timeout=30,
    )
    return r.returncode == 0, (r.stdout + r.stderr).strip()


# --------------------------------------------------------------- transcript mining
def _iter_usage_entries(days):
    cutoff = datetime.now() - timedelta(days=days)
    for path in glob(os.path.join(PROJECTS, "**", "*.jsonl"), recursive=True):
        try:
            with open(path) as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    # HANDOFF gotcha: skip <synthetic> and all-zero-usage entries,
                    # or context reads as 0 and every heuristic below is garbage.
                    if e.get("model") == "<synthetic>":
                        continue
                    msg = e.get("message") or {}
                    usage = (msg.get("usage") if isinstance(msg, dict) else None) or e.get("usage") or {}
                    if not any(usage.get(k) for k in ("input_tokens", "output_tokens",
                                                      "cache_read_input_tokens",
                                                      "cache_creation_input_tokens")):
                        continue
                    ts = e.get("timestamp")
                    if ts:
                        try:
                            if datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None) < cutoff:
                                continue
                        except ValueError:
                            pass
                    model = e.get("model") or (msg.get("model") if isinstance(msg, dict) else None) or ""
                    yield path, model, usage
        except OSError:
            continue


# Premium tiers, by name (mirrors live_advisor's price hint, no import needed).
_PREMIUM = ("opus", "fable", "mythos")


def mine(days=7):
    """Deterministic scan -> a brief of costly patterns for the model to expand.
    Heuristic, and labelled as such: it points the model at where to look, it
    does not itself decide a technique exists."""
    big_prompts = 0
    cold_cache = 0
    premium_small = 0     # wrong-model: premium tier used for a trivial turn
    compounding = 0       # stale/compounding: dragging a huge context turn after turn
    total = 0
    for _path, model, u in _iter_usage_entries(days):
        total += 1
        prompt = (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                  + u.get("cache_creation_input_tokens", 0))
        out = u.get("output_tokens", 0)
        read = u.get("cache_read_input_tokens", 0)
        if prompt > 100_000:
            big_prompts += 1
        if prompt and read / prompt < 0.5 and prompt > 20_000:
            cold_cache += 1
        if any(p in model.lower() for p in _PREMIUM) and 0 < out < 300 and prompt < 20_000:
            premium_small += 1
        if read > 200_000:
            compounding += 1
    signals = []
    if big_prompts:
        signals.append({
            "pattern": "large-context-prompts", "count": big_prompts,
            "brief": "Prompts over 100k tokens recur. Is there a technique node for "
                     "compacting or graph-summarising a codebase instead of dumping files "
                     "(candidate: graphify-code)? Propose one if a primary doc supports it.",
        })
    if cold_cache:
        signals.append({
            "pattern": "cold-cache-large-prompts", "count": cold_cache,
            "brief": "Large prompts arrive with <50% cache reuse. Is the prompt-ordering / "
                     "stable-prefix technique covered? Propose or refine a node if a doc supports it.",
        })
    if premium_small:
        signals.append({
            "pattern": "premium-model-for-trivial-turns", "count": premium_small,
            "brief": "A premium model (Opus/Fable) answered many tiny turns. This is a "
                     "wrong-model-choice signal for the digest: suggest Sonnet/Haiku for "
                     "answer-only work. Confirm the model-fit node covers it.",
        })
    if compounding:
        signals.append({
            "pattern": "compounding-context", "count": compounding,
            "brief": "Sessions drag >200k tokens of context turn after turn (stale/compounding, "
                     "eating tokens). Suggest a fresh chat or /compact. Confirm a staleness node exists.",
        })
    return {"window_days": days, "entries_scanned": total, "signals": signals}


# --------------------------------------------------------------- orchestration
def reweight():
    r = subprocess.run([sys.executable, KNOWLEDGE_CLI, "learn"], capture_output=True, text=True, timeout=60)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def ingest(candidates_path, apply=False, check_net=True):
    cands = jload(candidates_path, None)
    if cands is None:
        return {"error": f"could not read candidates file: {candidates_path}"}
    if isinstance(cands, dict):
        cands = cands.get("nodes", [])
    ids, titles = existing_ids_titles()
    out = {"merge": [], "hold": [], "reject": [], "applied": []}
    for node in cands:
        verdict, reasons = validate_candidate(node, ids, titles, check_net=check_net)
        rec = {"id": node.get("id"), "title": node.get("title"), "reasons": reasons}
        out[verdict].append(rec)
        if verdict == "merge" and apply:
            ok, msg = merge_node(node)
            out["applied"].append({"id": node.get("id"), "ok": ok, "msg": msg})
            if ok:  # keep later candidates from duplicating a just-merged node
                ids.add(str(node.get("id", "")).lower())
                titles.add(_norm(node.get("title", "")))
    return out


def once_per_day():
    last = jload(STAMP, None) if os.path.exists(STAMP) else None
    today = datetime.now().strftime("%Y-%m-%d")
    if last == today:
        return False
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(STAMP, "w") as f:
        json.dump(today, f)
    return True


# --------------------------------------------------------------- selftest
def selftest():
    ids, titles = {"prompt-spec"}, {_norm("The five parts of a well-specified prompt")}
    good = {
        "id": "graphify-code", "domain": "context", "title": "Summarise a codebase as a graph",
        "summary": "Represent structure instead of dumping files.", "fix": "Send a dependency map.",
        "effort": "medium", "min_stakes": "standard", "skip_when": "single small file",
        "triggers": {"keywords": ["codebase", "many files"]},
        "source": {"title": "Anthropic docs", "url": "https://docs.anthropic.com/"},
    }
    cases = {
        "uncited-rejected": ({**good, "source": {}}, "reject"),
        "empty-triggers-rejected": ({**good, "triggers": {}}, "reject"),
        "dup-id-rejected": ({**good, "id": "prompt-spec"}, "reject"),
        "nonprimary-host-held": ({**good, "source": {"url": "https://medium.com/x"}}, "hold"),
    }
    ok = True
    for name, (node, want) in cases.items():
        got, reasons = validate_candidate(node, set(ids), set(titles), check_net=False)
        flag = "PASS" if got == want else "FAIL"
        if got != want:
            ok = False
        print(f"  [{flag}] {name}: got '{got}' want '{want}' ({'; '.join(reasons)})")
    # good node, net check skipped -> should merge
    got, reasons = validate_candidate(good, set(ids), set(titles), check_net=False)
    print(f"  [{'PASS' if got == 'merge' else 'FAIL'}] good-node-merges: got '{got}'")
    ok = ok and got == "merge"
    print("selftest:", "OK" if ok else "FAILED")
    return 0 if ok else 1


# --------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if args[0] == "--selftest":
        return selftest()

    cmd = args[0]
    rest = args[1:]
    as_json = "--json" in rest
    if cmd == "mine":
        days = _intflag(rest, "--days", 7)
        print(json.dumps(mine(days), indent=2))
    elif cmd == "ingest":
        files = [a for a in rest if not a.startswith("--")]
        if not files:
            print("usage: knowledge_refresh.py ingest <candidates.json> [--apply] [--no-net]")
            return 2
        res = ingest(files[0], apply="--apply" in rest, check_net="--no-net" not in rest)
        print(json.dumps(res, indent=2))
    elif cmd == "reweight":
        ok, msg = reweight()
        print(msg or ("ok" if ok else "failed"))
    elif cmd == "run":
        if not once_per_day() and "--force" not in rest:
            print("already refreshed today (use --force to override)")
            return 0
        report = {"mined": mine(_intflag(rest, "--days", 7))}
        cand = _strflag(rest, "--candidates")
        if cand:
            report["ingest"] = ingest(cand, apply="--apply" in rest, check_net="--no-net" not in rest)
        ok, msg = reweight()
        report["reweight"] = {"ok": ok, "msg": msg}
        print(json.dumps(report, indent=2) if as_json else _human(report))
    else:
        print(f"unknown command: {cmd}")
        return 2
    return 0


def _intflag(rest, name, default):
    for i, a in enumerate(rest):
        if a == name and i + 1 < len(rest):
            try:
                return int(rest[i + 1])
            except ValueError:
                return default
        if a.startswith(name + "="):
            try:
                return int(a.split("=", 1)[1])
            except ValueError:
                return default
    return default


def _strflag(rest, name):
    for i, a in enumerate(rest):
        if a == name and i + 1 < len(rest):
            return rest[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def _human(report):
    lines = ["CTO KNOWLEDGE REFRESH"]
    m = report.get("mined", {})
    lines.append(f"  mined {m.get('entries_scanned', 0)} usage entries "
                 f"({m.get('window_days')}d) -> {len(m.get('signals', []))} signal(s)")
    for s in m.get("signals", []):
        lines.append(f"    - {s['pattern']} x{s['count']}: {s['brief'][:80]}...")
    ing = report.get("ingest")
    if ing and "error" not in ing:
        lines.append(f"  ingest: {len(ing['merge'])} merge, {len(ing['hold'])} hold, "
                     f"{len(ing['reject'])} reject, {len(ing.get('applied', []))} applied")
    rw = report.get("reweight", {})
    lines.append(f"  reweight: {'ok' if rw.get('ok') else 'skipped/failed'}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
