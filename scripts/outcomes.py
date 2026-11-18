#!/usr/bin/env python3
"""The outcome report: the input to CTO's feedback loop, built from derived counters only.

Implements the payload in docs/telemetry-schema.md. Off by default, and nothing
leaves this machine until the user turns sharing on, knowingly, after seeing
the exact payload (`settings share` prints it). Then, at most once a week,
send() posts it to tokencoach.dev; turning sharing off also deletes what was
sent. send() and forget() are the only network code here.

The payload holds counts, buckets, our own corpus ids and a random install id.
Never prompts, code, paths, project names, exact amounts or timestamps finer
than a week. Every key is checked against a fixed allowlist before printing or
sending, and an id that is not in the shipped corpus (a technique this user
taught CTO locally, say) goes out only as "local", so a name they chose cannot
leave. The server checks the same shape again and stores only what it rebuilt.

  outcomes.py            print the payload, and whether sharing is on
  outcomes.py --save     also write it to ~/.claude/token-coach/outcomes-<week>.json
  outcomes.py on         turn weekly sharing on
  outcomes.py off        turn it off and delete what was sent
  outcomes.py send       send now, if sharing is on
"""
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
WINDOW_DAYS = 28          # nudges need weeks to grade; bands describe the last week

API = os.environ.get("TOKEN_COACH_OUTCOMES_URL") or "https://tokencoach.dev/api/o"
UA = "cto-plugin (+https://tokencoach.dev)"      # Cloudflare refuses Python's default agent
CONFIG = os.path.join(BASE, "config.json")
STATE = os.path.join(BASE, "outcomes_state.json")
LAST = os.path.join(BASE, "outcomes-last-sent.json")
# tips with no corpus node: fixed names from live_advisor.py, nothing else
PUBLIC_KEYS = {"ctx50", "ctx70", "ctx85", "cold", "rightsize"}

ALLOWED = {
    "schema": None, "install_id": None, "period": None, "plugin_version": None,
    "corpus_version": None, "holdout": None,
    "env": {"os", "client"},
    "features": "*",                                   # our own feature names -> counts
    "nudges": {"id", "fired", "graded", "acted"},
    "arms": {"id", "arm", "tips", "decided", "adopted", "won", "lost", "flat", "inconclusive", "no_headroom"},
    "bands": {"context", "cache_warm", "model_mix"},
    "savings_band": None,
    "activation": {"first_aha", "days_active"},
}


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def install_id():
    """Random, generated here, never derived from the machine or the user."""
    p = os.path.join(BASE, "install_id")
    try:
        with open(p) as f:
            v = f.read().strip()
            uuid.UUID(v)
            return v
    except (OSError, ValueError):
        v = str(uuid.uuid4())
        try:
            os.makedirs(BASE, mode=0o700, exist_ok=True)
            with open(p, "w") as f:
                f.write(v)
        except OSError:
            pass
        return v


def band(value, edges, labels):
    for edge, label in zip(edges, labels):
        if value < edge:
            return label
    return labels[-1]


def public_id(rec, ids, m2n):
    """The only names that may leave: shipped corpus ids and CTO's fixed tip
    names. Anything else (a locally taught technique) reads "local"."""
    node = rec.get("node")
    if node:
        return node if node in ids else "local"
    key = rec.get("key")
    if key in PUBLIC_KEYS:
        return key
    mapped = m2n.get(rec.get("metric") or "")
    return mapped if mapped in ids else "other"


def arm_rows(hist, ids, m2n):
    """Shown versus held back, per tip, since the holdout began: what the proof
    protocol pools. Cumulative, so the newest report from an install is enough
    and nothing is counted twice. Rows from before the holdout have no arm."""
    import adoption as A
    import roi_ledger as R
    decided = A.decided()
    tagged = [r for r in R.load_ledger(include_held=True) if r.get("arm") in ("fired", "held")]
    rows = {}

    def row(rec):
        key = (public_id(rec, ids, m2n), rec["arm"])
        return rows.setdefault(key, {"id": key[0], "arm": key[1], "tips": 0, "decided": 0, "adopted": 0, "won": 0,
                                     "lost": 0, "flat": 0, "inconclusive": 0, "no_headroom": 0})

    for rec in tagged:
        r = row(rec)
        r["tips"] += 1
        d = decided.get(rec.get("id"))
        if d:
            r["decided"] += 1
            r["adopted"] += 1 if d.get("adopted") else 0
    for arm in ("fired", "held"):
        for rec in R.independent([x for x in tagged if x["arm"] == arm]):
            try:
                verdict = R.grade(rec, hist).get("verdict")
            except Exception:
                continue
            if verdict in ("won", "lost", "flat", "inconclusive", "no_headroom"):
                row(rec)[verdict] += 1
    return sorted(rows.values(), key=lambda r: (-r["tips"], r["id"], r["arm"]))


def build():
    import corpus
    import roi_ledger as R
    now = datetime.now()
    y, w, _ = now.isocalendar()
    hist = R.load_history()
    week = [e for e in hist if e["_ts"] >= (now - timedelta(days=7)).timestamp()]

    # which techniques fired, and did the numbers move after (from the local grader)
    graph, _ = corpus.load_best("graph.json")
    m2n = (graph or {}).get("metric_to_node") or {}
    ids = {n.get("id") for n in (graph or {}).get("nodes") or []}
    per = {}
    cutoff = (now - timedelta(days=WINDOW_DAYS)).timestamp()
    for rec in R.load_ledger():
        if rec.get("ts", 0) < cutoff:
            continue
        nid = public_id(rec, ids, m2n)
        if nid == "other":
            continue
        row = per.setdefault(nid, {"id": nid, "fired": 0, "graded": 0, "acted": 0})
        row["fired"] += 1
        try:
            g = R.grade(rec, hist)
        except Exception:
            continue
        if g.get("status") == "graded":
            row["graded"] += 1
            if g.get("material") and (g.get("moved") or 0) > 0:
                row["acted"] += 1

    ctx = {"0-50": 0, "50-70": 0, "70-85": 0, "85+": 0}
    warm = {"cold": 0, "warm": 0}
    mix = {"opus": 0.0, "sonnet": 0.0, "haiku": 0.0, "other": 0.0}
    for e in week:
        wdw = float(e.get("window") or 200_000)
        share = float(e.get("end_context") or 0) / wdw if wdw else 0.0
        ctx[band(share, (0.5, 0.7, 0.85), ("0-50", "50-70", "70-85", "85+"))] += 1
        warm["warm" if float(e.get("read_share") or 0) >= 0.7 else "cold"] += 1
        for model, cost in (e.get("models") or {}).items():
            fam = next((f for f in ("opus", "sonnet", "haiku") if f in model.lower()), "other")
            mix[fam] += float(cost or 0)
    tot = sum(mix.values())
    mix = {k: round(v / tot, 2) for k, v in mix.items()} if tot else {k: 0.0 for k in mix}

    saved = 0.0
    try:
        for rec in R.load_ledger():
            g = R.grade(rec, hist)
            if g.get("status") == "graded" and g.get("material") and (g.get("moved") or 0) > 0:
                vals = [v for v in (g.get("d1"), g.get("d2")) if v is not None]
                saved += max(0.0, min(vals)) if vals else 0.0
    except Exception:
        pass
    days_active = len({datetime.fromtimestamp(e["_ts"]).date() for e in week})

    usage = []
    try:
        with open(os.path.join(BASE, "usage.jsonl"), errors="replace") as f:
            for line in f:
                try:
                    usage.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    features = {}
    for u in usage:
        if u.get("ts", 0) >= (now - timedelta(days=7)).timestamp() and u.get("feature"):
            features[str(u["feature"])[:32]] = features.get(str(u["feature"])[:32], 0) + 1

    return {
        "schema": 2,
        "install_id": install_id(),
        "period": f"{y}-W{w:02d}",
        "plugin_version": corpus.plugin_version(),
        "corpus_version": corpus.active_version(),
        "holdout": jload(CONFIG, {}).get("holdout") is not False,
        "env": {"os": {"darwin": "darwin", "linux": "linux"}.get(sys.platform, "win"),
                "client": "claude-code"},
        "features": features,
        "nudges": sorted(per.values(), key=lambda r: -r["fired"]),
        "arms": arm_rows(hist, ids, m2n),
        "bands": {"context": ctx, "cache_warm": warm, "model_mix": mix},
        "savings_band": band(saved, (50, 200, 1000), ("0-50", "50-200", "200-1k", "1k+")),
        "activation": {"first_aha": saved > 0,
                       "days_active": band(days_active, (1, 3, 5), ("0", "1-2", "3-4", "5-7"))},
    }


def check_allowlist(p):
    """→ list of keys outside the allowlist. Anything here blocks printing."""
    bad = [k for k in p if k not in ALLOWED]
    for k, allowed in ALLOWED.items():
        v = p.get(k)
        if allowed in (None, "*") or v is None:
            continue
        rows = v if isinstance(v, list) else [v]
        for row in rows:
            if isinstance(row, dict):
                bad += [f"{k}.{kk}" for kk in row if kk not in allowed]
    return bad


def enabled():
    return jload(CONFIG, {}).get("share") is True and not os.environ.get("TOKEN_COACH_OFFLINE")


def _set_share(on):
    cfg = jload(CONFIG, {})
    cfg["share"] = bool(on)
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=2)


def _request(method, body, timeout):
    import urllib.request
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def send(timeout=5.0, force=False):
    """Post this week's report, at most once a week, only after opt-in.
    → off | already | refused | sent | failed. Never raises: a session must
    never suffer for this, and a failed send simply tries again next session."""
    try:
        if not enabled():
            return "off"
        p = build()
        st = jload(STATE, {})
        if st.get("sent_period") == p["period"] and not force:
            return "already"
        if check_allowlist(p):
            return "refused"
        _request("POST", p, timeout)
        with open(STATE, "w") as f:
            json.dump({"sent_period": p["period"], "sent_at": round(time.time())}, f)
        with open(LAST, "w") as f:                 # so the user can read what actually went
            json.dump(p, f, indent=2)
        return "sent"
    except Exception:
        return "failed"


def forget(timeout=8.0):
    """Ask the server to delete everything sent under this install's random id."""
    try:
        _request("DELETE", {"install_id": install_id()}, timeout)
        for path in (STATE, LAST):
            try:
                os.remove(path)
            except OSError:
                pass
        return True
    except Exception:
        return False


def status_line():
    if not enabled():
        return "off (the default). `settings share` shows the exact report; `settings share on` starts sending it weekly"
    st = jload(STATE, {})
    last = f"last sent {st['sent_period']}" if st.get("sent_period") else "nothing sent yet"
    return f"on, weekly, counts only ({last}). `settings share off` stops it and deletes what was sent"


def main():
    args = sys.argv[1:]
    cmd = args[0] if args and not args[0].startswith("-") else None
    if cmd == "off":
        _set_share(False)
        print("Outcome sharing is off."
              + (" What was sent has been deleted." if forget() else
                 " Could not reach the server to delete what was sent, if anything; run this again online."))
        return 0
    if cmd == "send":
        print(f"outcome report: {send(force='--force' in args)}")
        return 0
    if cmd not in (None, "on"):
        print("usage: outcomes.py [on | off | send] [--save] [--json]", file=sys.stderr)
        return 2
    p = build()
    bad = check_allowlist(p)
    if bad:
        print(f"outcome report refused: fields outside the allowlist: {', '.join(bad)}",
              file=sys.stderr)
        return 1
    text = json.dumps(p, indent=2)
    if "--json" in args:
        print(text)
        return 0
    if cmd == "on":
        _set_share(True)
    print("CTO OUTCOME REPORT · the exact payload, and nothing else\n")
    print(text)
    print("\n  Counts, buckets and CTO's own technique ids only: no prompts, code, paths,")
    print("  project names, exact amounts, or times finer than a week.")
    print(f"  Sharing: {status_line()}.")
    if "--save" in args:
        out = os.path.join(BASE, f"outcomes-{p['period']}.json")
        with open(out, "w") as f:
            f.write(text + "\n")
        print(f"  saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
