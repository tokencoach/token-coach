#!/usr/bin/env python3
"""The corpus: what CTO knows, kept as data so it can change without a release.

Own the fundamentals. The code does three durable things: measure usage from
local transcripts, match a task to the techniques that apply at its size, and
grade whether advice paid off. *What* it knows (the techniques with their
applicability gates, and the price of every model) is data in
skills/token-optimization/knowledge/. A new technique or a new model tomorrow is
a data update that reaches every install within a day, not a plugin release.

Two copies can exist:
  bundled  skills/token-optimization/knowledge/   shipped with the plugin
  synced   ~/.claude/token-coach/corpus/          fetched once a day
The higher corpus_version wins. A synced file is written only after its sha256
matched the manifest and it passed the same validation the bundled copy is
published with. A failed or partial download changes nothing.

What a sync sends: one plain GET for manifest.json, and GETs for the files when
they changed. No identifiers, no query string, nothing about the user or their
usage. Off with `cto settings sync off`, or TOKEN_COACH_OFFLINE=1.

Trust: the corpus is this repository's knowledge/ directory, published to
tokencoach.dev by the same release that ships the plugin (ops/deploy_site.sh,
behind the maintainer's approval), so it adds no new party to trust. Validation (schema, size caps, a denylist for shell
and instruction-override text) is defence in depth, because node text reaches
the model through the hooks.

  corpus.py status          what is active, and the last sync
  corpus.py sync [--force]  check now (still validates everything)
  corpus.py check [url]     verify a published copy without installing it
  corpus.py publish         maintainer: validate, bump corpus_version, write manifest
"""
import hashlib
import json
import os
import re
import sys
import time
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.normpath(os.path.join(HERE, "..", "skills", "token-optimization", "knowledge"))
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
SYNCED = os.path.join(BASE, "corpus")
STATE = os.path.join(BASE, "corpus_sync.json")
FILES = ("graph.json", "prices.json")
DEFAULT_URL = "https://tokencoach.dev/corpus/"   # copied from knowledge/ by ops/deploy_site.sh
MIN_PLUGIN = "0.49.0"          # oldest plugin that understands this corpus schema (Phase 1b metrics)
SYNC_EVERY_S = 86400
MAX_FILE_BYTES = 2_000_000
MAX_MANIFEST_BYTES = 65_536

# The node schema. knowledge.py imports these, so the gate that admits a
# user-taught node and the gate that admits a synced one are the same gate.
NODE_REQUIRED = ("id", "domain", "title", "summary", "fix",
                 "effort", "min_stakes", "skip_when")
EFFORTS = ("trivial", "small", "medium", "large")
STAKES = ["throwaway", "standard", "crucial"]
METRICS = ("read_share", "premium_share", "overrun_share", "cost_per_session", "none",
           "base_context", "tool_result_share", "sidechain_share", "skill_share",
           "high_effort_share", "cost_per_firing")
TEXT_CAPS = {"title": 160, "summary": 1500, "fix": 1500, "skip_when": 600}
RISKY = re.compile(
    r"rm\s+-rf|\|\s*(ba|z)?sh\b|\bsudo\s|\bchmod\s+777|"
    r"ignore\s+(all|any|previous|prior)\s+(instructions|rules)|http://", re.I)
FRAG = re.compile(r"^[a-z0-9.\-\[\]]{1,40}$")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def version_of(obj):
    try:
        return int((obj or {}).get("corpus_version") or 0)
    except (TypeError, ValueError):
        return 0


def _vtuple(v):
    out = []
    for part in str(v or "0").split("."):
        m = re.match(r"\d+", part)
        out.append(int(m.group()) if m else 0)
    return tuple(out)


def plugin_version():
    p = _read(os.path.join(HERE, "..", ".claude-plugin", "plugin.json")) or {}
    return p.get("version", "0")


# ------------------------------------------------------------------ validation
def validate_graph(g):
    """→ list of problems; empty means admissible."""
    if not isinstance(g, dict):
        return ["graph is not an object"]
    nodes = g.get("nodes")
    if not isinstance(nodes, list) or len(nodes) < 10:
        return ["graph has fewer than 10 nodes"]
    domains = g.get("domains") or {}
    errs, ids = [], set()
    for n in nodes:
        if not isinstance(n, dict):
            errs.append("a node is not an object")
            continue
        nid = str(n.get("id") or "?")
        missing = [k for k in NODE_REQUIRED if not n.get(k)]
        if missing:
            errs.append(f"{nid}: missing {', '.join(missing)}")
            continue
        if not re.match(r"^[a-z0-9-]{1,60}$", nid):
            errs.append(f"{nid}: bad id")
        if nid in ids:
            errs.append(f"{nid}: duplicate id")
        ids.add(nid)
        if n["effort"] not in EFFORTS:
            errs.append(f"{nid}: effort {n['effort']!r}")
        if n["min_stakes"] not in STAKES:
            errs.append(f"{nid}: min_stakes {n['min_stakes']!r}")
        if n.get("max_stakes") and n["max_stakes"] not in STAKES:
            errs.append(f"{nid}: max_stakes {n['max_stakes']!r}")
        if domains and n["domain"] not in domains:
            errs.append(f"{nid}: unknown domain {n['domain']!r}")
        if n.get("metric") and n["metric"] not in METRICS:
            errs.append(f"{nid}: metric {n['metric']!r}")
        for field, cap in TEXT_CAPS.items():
            v = n.get(field)
            if isinstance(v, str) and len(v) > cap:
                errs.append(f"{nid}: {field} over {cap} chars")
        blob = json.dumps(n, ensure_ascii=False)
        if RISKY.search(blob):
            errs.append(f"{nid}: contains text the corpus never needs (shell or override)")
    for e in g.get("edges") or []:
        if not isinstance(e, dict) or e.get("from") not in ids or e.get("to") not in ids:
            errs.append(f"edge {e!r:.60} points at an unknown node")
    for m, nid in (g.get("metric_to_node") or {}).items():
        if nid not in ids:
            errs.append(f"metric_to_node {m} -> unknown node {nid}")
    for d, m in (g.get("domain_metric") or {}).items():
        if m not in METRICS:
            errs.append(f"domain_metric {d} -> {m!r}")
    return errs


def validate_prices(p):
    if not isinstance(p, dict):
        return ["prices is not an object"]
    errs = []
    rows = p.get("rows")
    if not isinstance(rows, list) or len(rows) < 3:
        return ["prices has fewer than 3 rows"]
    frags = []
    for r in rows:
        ok = (isinstance(r, list) and len(r) == 3 and isinstance(r[0], str)
              and FRAG.match(r[0]) and all(isinstance(x, (int, float)) for x in r[1:])
              and 0 < r[1] <= 1000 and 0 < r[2] <= 1000)
        if not ok:
            errs.append(f"bad price row {r!r:.60}")
            continue
        frags.append(r[0])
    # First substring match wins, so a row sitting below a shorter fragment it
    # contains can never be reached. That exact bug once priced Sonnet 5 at $3.
    for i, a in enumerate(frags):
        for b in frags[i + 1:]:
            if a in b:
                errs.append(f"row {b!r} is shadowed by {a!r} above it")
    d = p.get("default")
    if not (isinstance(d, list) and len(d) == 2 and all(isinstance(x, (int, float)) and x > 0 for x in d)):
        errs.append("default must be [input, output]")
    for r in p.get("cache_read_override") or []:
        if not (isinstance(r, list) and len(r) == 2 and FRAG.match(str(r[0]))
                and isinstance(r[1], (int, float)) and 0 < r[1] <= 1):
            errs.append(f"bad cache_read_override {r!r:.60}")
    mult = p.get("multipliers") or {}
    for k in ("cache_read", "cache_write_5m", "cache_write_1h"):
        v = mult.get(k)
        if not (isinstance(v, (int, float)) and 0 < v <= 5):
            errs.append(f"multipliers.{k} missing or out of range")
    known = set(frags)
    for t in p.get("tiers") or []:
        if not (isinstance(t, list) and len(t) == 4 and t[0] in known
                and isinstance(t[1], int) and t[1] > 0
                and all(isinstance(x, (int, float)) and 0 < x <= 1000 for x in t[2:])):
            errs.append(f"bad tier {t!r:.60} (needs a row fragment, a token threshold, input, output)")
    for f in p.get("big_context") or []:
        if not (isinstance(f, str) and FRAG.match(f)):
            errs.append(f"bad big_context entry {f!r:.40}")
    try:
        date.fromisoformat(str(p.get("verified")))
    except ValueError:
        errs.append("verified must be YYYY-MM-DD")
    return errs


VALIDATORS = {"graph.json": validate_graph, "prices.json": validate_prices}


def validate_manifest(m):
    if not isinstance(m, dict):
        return ["manifest is not an object"]
    errs = []
    if version_of(m) < 1:
        errs.append("manifest has no corpus_version")
    files = m.get("files")
    if not isinstance(files, dict) or not files:
        return errs + ["manifest lists no files"]
    for name, meta in files.items():
        if not isinstance(meta, dict):
            errs.append(f"{name}: no metadata")
            continue
        if not re.match(r"^[0-9a-f]{64}$", str(meta.get("sha256") or "")):
            errs.append(f"{name}: bad sha256")
        b = meta.get("bytes")
        if not (isinstance(b, int) and 0 < b <= MAX_FILE_BYTES):
            errs.append(f"{name}: bad size")
    return errs


# ------------------------------------------------------------------ loading
def load_best(name):
    """→ (object, "bundled" | "synced"). The synced copy is used only when it is
    newer AND still validates; anything else falls back to the bundled one."""
    bundled = _read(os.path.join(BUNDLED, name))
    man = _read(os.path.join(SYNCED, "manifest.json")) or {}
    if name in (man.get("files") or {}):
        s = _read(os.path.join(SYNCED, name))
        check = VALIDATORS.get(name)
        if s is not None and version_of(s) > version_of(bundled) and check and not check(s):
            return s, "synced"
    return bundled, "bundled"


# ------------------------------------------------------------------ sync
def _config():
    return _read(os.path.join(BASE, "config.json")) or {}


def offline():
    if os.environ.get("TOKEN_COACH_OFFLINE"):
        return True
    return _config().get("sync") is False


def corpus_url():
    return (os.environ.get("TOKEN_COACH_CORPUS_URL") or _config().get("corpus_url")
            or DEFAULT_URL).rstrip("/") + "/"


def _get(url, cap, timeout):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "cto-corpus/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(cap + 1)
    if len(raw) > cap:
        raise ValueError(f"response over {cap} bytes")
    return raw


def _atomic_write(path, raw):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, path)


def _save_state(st):
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(STATE, "w") as f:
            json.dump(st, f)
    except OSError:
        pass


def active_version():
    return max(version_of(load_best(n)[0]) for n in FILES)


class _Refused(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _fetch_manifest(base, timeout):
    try:
        man = json.loads(_get(base + "manifest.json", MAX_MANIFEST_BYTES, timeout).decode("utf-8"))
    except Exception as e:
        raise _Refused("unreachable", f"{e.__class__.__name__}: {str(e)[:100]}")
    errs = validate_manifest(man)
    if errs:
        raise _Refused("rejected", errs[0])
    return man


def _fetch_files(base, man, timeout):
    """Every file the manifest lists that this plugin knows, checked exactly as
    a sync checks it. → {name: raw bytes}, or raises _Refused."""
    fetched = {}
    for name, meta in man["files"].items():
        if name not in VALIDATORS:
            continue                      # a file this plugin does not know: ignore
        try:
            raw = _get(base + name, meta["bytes"], timeout)
        except Exception as e:
            raise _Refused("unreachable", f"{name}: {e.__class__.__name__}")
        if len(raw) != meta["bytes"] or hashlib.sha256(raw).hexdigest() != meta["sha256"]:
            raise _Refused("rejected", f"{name}: sha256 or size does not match the manifest")
        try:
            obj = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise _Refused("rejected", f"{name}: not JSON")
        errs = VALIDATORS[name](obj)
        if errs:
            raise _Refused("rejected", f"{name}: {errs[0]}")
        if version_of(obj) != version_of(man):
            raise _Refused("rejected", f"{name}: version does not match the manifest")
        fetched[name] = raw
    if not fetched:
        raise _Refused("rejected", "manifest lists no file this plugin can use")
    return fetched


def check(base, timeout=10.0):
    """Fetch and verify a published corpus without installing it: what a sync
    would accept from `base` (a URL, or file:// for a staged copy).
    → (ok, detail). Used before a deploy and by the uptime check."""
    base = base.rstrip("/") + "/"
    try:
        man = _fetch_manifest(base, timeout)
        fetched = _fetch_files(base, man, timeout)
    except _Refused as e:
        return False, f"{e.status}: {e.detail}"
    return True, f"corpus {version_of(man)}, {len(fetched)} file(s) verified"


def sync(url=None, timeout=4.0, force=False):
    """→ {"status": updated|current|skipped|off|unreachable|rejected|needs-update,
          "detail": str}. Never raises."""
    now = time.time()
    st = _read(STATE) or {}
    if offline():
        return {"status": "off", "detail": "sync is off (settings sync on to resume)"}
    if not force and now - float(st.get("checked_at") or 0) < SYNC_EVERY_S:
        return {"status": "skipped", "detail": "checked within the last day"}
    base = (url.rstrip("/") + "/") if url else corpus_url()

    def done(status, detail):
        st.update({"checked_at": now, "last_status": status, "last_detail": detail[:160]})
        _save_state(st)
        return {"status": status, "detail": detail}

    try:
        man = _fetch_manifest(base, timeout)
    except _Refused as e:
        return done(e.status, e.detail)
    if _vtuple(plugin_version()) < _vtuple(man.get("min_plugin") or "0"):
        return done("needs-update", f"corpus {version_of(man)} needs plugin "
                                    f"{man.get('min_plugin')}; update the plugin to get it")
    current = active_version()
    if version_of(man) <= current:
        return done("current", f"corpus {current} is current")
    try:
        fetched = _fetch_files(base, man, timeout)
    except _Refused as e:
        return done(e.status, e.detail)
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        os.makedirs(SYNCED, exist_ok=True)
        for name, raw in fetched.items():
            _atomic_write(os.path.join(SYNCED, name), raw)
        # the manifest goes last: it is what load_best trusts
        _atomic_write(os.path.join(SYNCED, "manifest.json"),
                      json.dumps(man, indent=2).encode("utf-8"))
    except OSError as e:
        return done("rejected", f"could not write: {e.__class__.__name__}")
    return done("updated", f"corpus {current} -> {version_of(man)}")


# ------------------------------------------------------------------ promote
def add_to_bundle(node, root=BUNDLED):
    """Maintainer step: put an approved node into the SHIPPED graph (not a
    user's local overlay). Replaces a node with the same id. The whole graph is
    re-validated before anything is written. → list of problems; empty = done."""
    path = os.path.join(root, "graph.json")
    g = _read(path)
    if not isinstance(g, dict):
        return ["bundled graph.json missing or unreadable"]
    node = {k: v for k, v in node.items() if not str(k).startswith("_")}
    g["nodes"] = [n for n in g["nodes"] if n.get("id") != node.get("id")] + [node]
    ids = {n.get("id") for n in g["nodes"]}
    edges = g.setdefault("edges", [])
    have = {(e.get("from"), e.get("to")) for e in edges}
    for rel in node.get("related") or []:
        if rel in ids and (node["id"], rel) not in have:
            edges.append({"from": node["id"], "to": rel, "type": "related"})
    errs = validate_graph(g)
    if errs:
        return errs
    with open(path, "wb") as f:
        f.write(_dump(g))
    return []


# ------------------------------------------------------------------ publish
def _dump(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def publish(root=BUNDLED):
    """Maintainer step, run by a human after the eval passes: validate both
    files, give them one new corpus_version, and write the manifest the
    clients check. Returns a list of problems; empty means published."""
    paths = {n: os.path.join(root, n) for n in FILES}
    objs = {n: _read(p) for n, p in paths.items()}
    errs = []
    for n, o in objs.items():
        errs += [f"{n}: {e}" for e in (VALIDATORS[n](o) if o is not None else ["missing or not JSON"])]
    if errs:
        return errs
    newv = max(version_of(o) for o in objs.values()) + 1
    files = {}
    for n, o in objs.items():
        ordered = {}
        for k, v in o.items():
            if k == "corpus_version":
                continue
            ordered[k] = v
            if k in ("generated", "verified"):
                ordered["corpus_version"] = newv
        ordered.setdefault("corpus_version", newv)
        raw = _dump(ordered)
        with open(paths[n], "wb") as f:
            f.write(raw)
        files[n] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    man = {"corpus_version": newv, "published": date.today().isoformat(),
           "min_plugin": MIN_PLUGIN, "files": files}
    with open(os.path.join(root, "manifest.json"), "wb") as f:
        f.write(_dump(man))
    return []


# ------------------------------------------------------------------ status
def status():
    st = _read(STATE) or {}
    rows = []
    for n in FILES:
        obj, src = load_best(n)
        rows.append((n, version_of(obj), src))
    return {"active": rows, "sync": ("off" if offline() else "on"), "url": corpus_url(),
            "last_status": st.get("last_status"), "last_detail": st.get("last_detail"),
            "checked_at": st.get("checked_at")}


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    if cmd == "sync":
        r = sync(force="--force" in args)
        print(f"corpus sync: {r['status']} ({r['detail']})")
        return 0 if r["status"] in ("updated", "current", "skipped", "off") else 1
    if cmd == "publish":
        errs = publish()
        if errs:
            print("corpus publish refused:")
            for e in errs[:20]:
                print(f"  - {e}")
            return 1
        print(f"corpus published: version {active_version()}, manifest written. "
              f"Commit and push the knowledge/ directory to release it.")
        return 0
    if cmd == "check":
        ok, detail = check(args[1] if len(args) > 1 else corpus_url())
        print(f"corpus check: {'ok' if ok else 'FAIL'} ({detail})")
        return 0 if ok else 1
    if cmd == "status":
        s = status()
        if "--json" in args:
            print(json.dumps(s, indent=1))
            return 0
        for n, v, src in s["active"]:
            print(f"  {n:<12} corpus {v} ({src})")
        when = (time.strftime("%Y-%m-%d %H:%M", time.localtime(s["checked_at"]))
                if s.get("checked_at") else "never")
        print(f"  sync {s['sync']}, last check {when}: {s.get('last_status') or 'none yet'}"
              + (f" ({s['last_detail']})" if s.get("last_detail") else ""))
        return 0
    print("usage: corpus.py status | sync [--force] | check [url] | publish", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
