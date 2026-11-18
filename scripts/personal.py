#!/usr/bin/env python3
"""The personal model: what CTO has learned about this user, per project.

Every piece of advice CTO gives is graded later against the user's own
sessions (roi_ledger). This module turns those grades into weights the
resolver ranks by, at three levels, each falling back to the one above:

    project   what worked in this repo
    user      what worked for this person across repos
    shared    the population prior (1.0 until opt-in outcome sharing exists)

Two rules keep it honest:

  * Weights are a pure function of the evidence. Every run recomputes them
    from scratch, so running the daily job twice changes nothing. (The old
    learner multiplied the saved weights each run, so the same four outcomes
    pushed every technique to the cap within days.)
  * Evidence is shrunk toward the level above: weight = (n*w + k*prior)/(n+k),
    k = 5 (docs/network-effects.md). One win nudges a weight; it takes a run of
    them to move it far.

A technique tried at least three times in a scope without a single measurable
gain is set aside there, and offered again after SET_ASIDE_DAYS. Safety advice
is never set aside.

Advice is graded against the sessions of the project it was given in when that
project has enough sessions on both sides; otherwise against all projects, and
the evidence then counts only at the user level.

Everything here is local: project keys, evidence and weights live in
~/.claude/token-coach/knowledge_weights.json and never leave the machine.

  personal.py learn                 recompute weights from graded advice
  personal.py show [--project K]    what CTO has learned about you
  personal.py weights [--project K] [--json]
  personal.py experiment start <technique> | stop | status | candidates [--project K]
"""
import json
import os
import re
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
WEIGHTS_PATH = os.path.join(BASE, "knowledge_weights.json")

K_PRIOR = 5                 # pseudo-observations the level above is worth
W_MIN, W_MAX = 0.5, 2.0
SET_ASIDE_AFTER = 3         # graded tries in a scope with no gain
SET_ASIDE_DAYS = 60
NEVER_SET_ASIDE = {"human-in-the-loop", "verification-first"}
MODEL = "evidence-v2"

DIM, RESET = "\033[2m", "\033[0m"


# ------------------------------------------------------------------ keys
def project_key(path):
    """Claude Code's own folder key for a working directory: every character
    that is not a letter or digit becomes '-'. history.jsonl records sessions
    under the same key (the transcript's parent folder name)."""
    return re.sub(r"[^A-Za-z0-9]", "-", path or "")


def key_from_transcript(transcript_path):
    return os.path.basename(os.path.dirname(transcript_path or ""))


def display_name(key):
    """A readable name for a project key, for local display only."""
    home = project_key(os.path.expanduser("~"))
    k = key[len(home):] if key.startswith(home) else key
    return k.strip("-") or "home folder"


# ------------------------------------------------------------------ evidence
def _graph_metric_map():
    try:
        import knowledge as K
        g = K.load_graph() or {}
        return g.get("metric_to_node", {})
    except Exception:
        return {}


def collect_evidence():
    """→ {node: {"user": counts, "projects": {key: counts}}}, where counts is
    {"n", "wins", "losses", "flat", "no_headroom", "inconclusive", "last_ts"}.
    Only graded advice counts; advice still inside its comparison window is
    pending, not evidence. A repeat fire inside an earlier fire's window is the
    same experiment (roi_ledger.independent), and an inconclusive grade (noise
    wider than the move we looked for) is kept visible but never counted."""
    import roi_ledger as R
    hist, led = R.load_history(), R.independent(R.load_ledger())
    proj_of = {e.get("session_id"): e.get("project") for e in hist}
    by_proj = {}
    for e in hist:
        by_proj.setdefault(e.get("project"), []).append(e)
    m2n = _graph_metric_map()

    ev = {}
    for rec in led:
        node = rec.get("node") or m2n.get(rec.get("metric") or "")
        if not node:
            continue
        proj = rec.get("project") or proj_of.get(rec.get("session_id"))
        scope_proj = None
        g = None
        if proj and proj in by_proj:
            try:
                g = R.grade(rec, by_proj[proj])
            except Exception:
                g = None
            if g and g.get("status") == "graded":
                scope_proj = proj
        if not g or g.get("status") != "graded":
            try:
                g = R.grade(rec, hist)
            except Exception:
                continue
        if g.get("status") != "graded":
            continue
        v = g.get("verdict")
        if v is None:   # a grader from before verdicts existed
            v = ("won" if (g.get("moved") or 0) > 0 else "lost") if g.get("material") else "flat"
        outcome = {"won": "wins", "lost": "losses", "flat": "flat",
                   "no_headroom": "no_headroom"}.get(v, "inconclusive")
        node_ev = ev.setdefault(node, {"user": _zero(), "projects": {}})
        _add(node_ev["user"], outcome, rec.get("ts"))
        if scope_proj:
            _add(node_ev["projects"].setdefault(scope_proj, _zero()), outcome, rec.get("ts"))
    return ev


def _zero():
    return {"n": 0, "wins": 0, "losses": 0, "flat": 0, "no_headroom": 0,
            "inconclusive": 0, "last_ts": 0.0}


def _add(c, outcome, ts):
    c[outcome] = c.get(outcome, 0) + 1
    if outcome == "inconclusive":
        return      # visible, never evidence: n, weights and set-aside ignore it
    c["n"] += 1
    c["last_ts"] = max(c["last_ts"], float(ts or 0))


# ------------------------------------------------------------------ weights
def shrink(c, prior):
    """(n * w_local + k * prior) / (n + k), where w_local runs from 0.5 (every
    try went the wrong way) to 2.0 (every try a measurable gain)."""
    n = c["n"]
    if n == 0:
        return prior
    w_local = min(W_MAX, max(W_MIN, 1.0 + (c["wins"] - c["losses"]) / n))
    return round(min(W_MAX, max(W_MIN, (n * w_local + K_PRIOR * prior) / (n + K_PRIOR))), 3)


def set_aside(node, c):
    """→ the timestamp until which a node is set aside in this scope, or 0."""
    if node in NEVER_SET_ASIDE:
        return 0.0
    if c["n"] >= SET_ASIDE_AFTER and c["wins"] == 0:
        until = c["last_ts"] + SET_ASIDE_DAYS * 86400
        return until if until > time.time() else 0.0
    return 0.0


def population_prior(node):
    """The shared prior. 1.0 until opt-in outcome sharing exists (tracker item
    10); then it ships inside the corpus as a per-node 'prior'."""
    try:
        import knowledge as K
        for n in (K.load_graph() or {}).get("nodes", []):
            if n.get("id") == node and isinstance(n.get("prior"), (int, float)):
                return float(n["prior"])
    except Exception:
        pass
    return 1.0


def learn(quiet=False):
    """Recompute every weight from the evidence and write the file."""
    ev = collect_evidence()
    out = {"_model": MODEL, "_updated": datetime.now().isoformat(timespec="seconds"),
           "_projects": {}, "_set_aside": {"user": {}}, "_evidence": ev}
    graded = 0
    for node, e in ev.items():
        graded += e["user"]["n"]
        w_user = shrink(e["user"], population_prior(node))
        out[node] = w_user
        until = set_aside(node, e["user"])
        if until:
            out["_set_aside"]["user"][node] = until
        for key, c in e["projects"].items():
            out["_projects"].setdefault(key, {})[node] = shrink(c, w_user)
            until = set_aside(node, c)
            if until:
                out["_set_aside"].setdefault(key, {})[node] = until
    out["_graded"] = graded
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    tmp = WEIGHTS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, WEIGHTS_PATH)
    if not quiet:
        _print_learn(out)
    return out


def load():
    try:
        with open(WEIGHTS_PATH) as f:
            w = json.load(f)
        return w if isinstance(w, dict) else {}
    except (OSError, ValueError):
        return {}


def weights_for(project=None, data=None):
    """{node: weight} for the resolver, for this project: the user level,
    overridden by the project level, with set-aside nodes at 0 (the resolver
    skips them and says why)."""
    data = load() if data is None else data
    w = {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, (int, float))}
    if project:
        w.update((data.get("_projects") or {}).get(project) or {})
    now = time.time()
    aside = dict((data.get("_set_aside") or {}).get("user") or {})
    if project:
        aside.update((data.get("_set_aside") or {}).get(project) or {})
    for node, until in aside.items():
        if until > now and node not in NEVER_SET_ASIDE:
            w[node] = 0.0
    return w


# ------------------------------------------------------------------ show
def _counts_line(c):
    parts = []
    if c["wins"]:
        parts.append(f"{c['wins']} helped")
    if c["losses"]:
        parts.append(f"{c['losses']} went the wrong way")
    if c["flat"]:
        parts.append(f"{c['flat']} changed nothing measurable")
    if c.get("no_headroom"):
        parts.append(f"{c['no_headroom']} found you already doing it")
    if c.get("inconclusive"):
        parts.append(f"{c['inconclusive']} too close to call yet")
    return ", ".join(parts) or "no graded tries yet"


def show(project=None, as_json=False):
    data = load()
    ev = data.get("_evidence") or {}
    if as_json:
        print(json.dumps({"project": project, "weights": weights_for(project, data),
                          "evidence": ev, "set_aside": data.get("_set_aside") or {},
                          "updated": data.get("_updated")}, indent=1))
        return 0
    print("WHAT CTO HAS LEARNED ABOUT YOU\n")
    if not ev:
        print("  Nothing graded yet. CTO grades each piece of advice against your own")
        print("  sessions about two weeks later; this view fills in as that happens.")
        return 0
    worked, didnt, unsure = [], [], []
    for node, e in sorted(ev.items()):
        c = (e["projects"].get(project) if project else None) or e["user"]
        if c["wins"] and c["wins"] >= c["losses"]:
            worked.append((node, c))
        elif c["n"] >= SET_ASIDE_AFTER and c["wins"] == 0:
            didnt.append((node, c))
        else:
            unsure.append((node, c))
    scope = f" in {display_name(project)}" if project else ""
    if worked:
        print(f"  Worked for you{scope}:")
        for node, c in worked:
            print(f"    {node}: {_counts_line(c)}")
    if didnt:
        print(f"\n  Set aside{scope} (tried, no measurable gain; CTO will try again later):")
        for node, c in didnt:
            print(f"    {node}: {_counts_line(c)}")
    if unsure:
        print(f"\n  Still learning{scope}:")
        for node, c in unsure:
            print(f"    {node}: {_counts_line(c)}")
    projects = sorted({k for e in ev.values() for k in e["projects"]})
    if projects and not project:
        print(f"\n  {DIM}Learned per project for: {', '.join(display_name(p) for p in projects)}{RESET}")
    print(f"\n  {DIM}All of this is computed and kept on this machine.{RESET}")
    return 0


def _print_learn(out):
    ev = out["_evidence"]
    n = out["_graded"]
    print(f"CTO KNOWLEDGE · learned from {n} graded piece(s) of advice "
          f"across {len(ev)} technique(s), {len(out['_projects'])} project(s)")
    for node in sorted(ev, key=lambda k: -out.get(k, 1.0)):
        print(f"  {node}: {out[node]:.2f} ({_counts_line(ev[node]['user'])})")
    aside = sum(len(v) for v in out["_set_aside"].values())
    if aside:
        print(f"  set aside in {aside} scope(s); offered again after {SET_ASIDE_DAYS} days")
    print(f"  {DIM}weights written to ~/.claude/token-coach/knowledge_weights.json (local, private){RESET}")


# ------------------------------------------------------------------ experiments
# One change at a time. People try five things in a week, can't tell which
# helped, and drift back. CTO offers ONE change per project, measures the metric
# it should move against that repo's own last two weeks, and reports kept or
# dropped two weeks later, then offers the next. An experiment is offered only
# where grading could confirm a result: the same headroom thresholds the ledger
# grades with (roi_ledger.MIN_EFFECT), and never on cost per session, which has
# no natural target.
EXP_PATH = os.path.join(BASE, "experiments.json")
EXP_DAYS = 14
EXP_GIVE_UP_DAYS = 28        # still not gradable after this: close, not evidence
EXP_OFFER_EVERY_DAYS = 7
EXP_RETRY_DAYS = 60          # don't re-run the same experiment in a repo sooner
EXP_EFFORTS = ("trivial", "small", "medium")
METRIC_WORDS = {
    "read_share": "the share of each prompt served from cache",
    "overrun_share": "how often a session fills its context",
    "premium_share": "the share of spend on the priciest models",
}


def _exp_load():
    try:
        with open(EXP_PATH) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _exp_save(d):
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    tmp = EXP_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, EXP_PATH)


def _project_hist(project, since=None):
    import roi_ledger as R
    return [e for e in R.load_history()
            if e.get("project") == project and (since is None or e["_ts"] >= since)]


def candidates(project, now=None):
    """Ranked experiment candidates for a project: [(score, node, metric,
    baseline)]. Score = what has worked for this user (weight) x how much room
    the repo has on the technique's metric."""
    import knowledge as K
    import roi_ledger as R
    now = now or time.time()
    hist = _project_hist(project, now - EXP_DAYS * 86400)
    if len(hist) < R.MIN_SESSIONS:
        return []
    graph = K.load_graph() or {}
    weights = weights_for(project)
    recent = {h["node"] for h in (_exp_load().get(project) or {}).get("history", [])
              if now - float(h.get("started") or 0) < EXP_RETRY_DAYS * 86400}
    out = []
    for n in graph.get("nodes", []):
        m = K.metric_for(n, graph)
        if m not in METRIC_WORDS or n.get("effort") not in EXP_EFFORTS:
            continue
        if n.get("min_stakes") == "crucial" or n["id"] in recent:
            continue
        if "knowledge, not work" in str(n.get("skip_when") or ""):
            continue                      # a fact to know, not a habit to try
        w = float(weights.get(n["id"], 1.0))
        if w <= 0:
            continue                      # set aside for this user or repo
        base = sum(R.metric_of(e, m) for e in hist) / len(hist)
        _, room_at = R.MIN_EFFECT[m]
        direction = R.METRICS[m][1]
        gap = (room_at - base) if direction > 0 else (base - room_at)
        if gap <= 0:
            continue                      # already doing well here
        out.append((round(w * gap, 4), n, m, base))
    # On a tie, the technique the graph names as the owner of that metric goes
    # first (premium share -> model-selection): it is the direct change, where a
    # neighbour on the same metric is usually a step removed.
    owner = {v: k for k, v in (graph.get("metric_to_node") or {}).items()}
    out.sort(key=lambda x: (-x[0], 0 if owner.get(x[1]["id"]) == x[2] else 1, x[1]["id"]))
    return out


def start(project, node_id, now=None):
    """Start an experiment: log it as a recommendation (so it is graded like
    all advice) and remember the baseline."""
    import knowledge as K
    import roi_ledger as R
    d = _exp_load()
    p = d.setdefault(project, {"active": None, "history": []})
    if p.get("active"):
        return None, "an experiment is already running here"
    graph = K.load_graph() or {}
    node = next((n for n in graph.get("nodes", []) if n["id"] == node_id), None)
    if not node:
        return None, f"no technique called {node_id}"
    m = K.metric_for(node, graph)
    if m not in METRIC_WORDS:
        return None, f"{node_id} has no metric an experiment can measure"
    hist = _project_hist(project, (now or time.time()) - EXP_DAYS * 86400)
    base = (sum(R.metric_of(e, m) for e in hist) / len(hist)) if hist else None
    rid = R.record("experiment", m, f"experiment: {node['title']}", node=node_id,
                   project=project, ts=now)
    p["active"] = {"node": node_id, "title": node["title"], "metric": m, "ledger_id": rid,
                   "started": now or time.time(), "baseline": base}
    _exp_save(d)
    return p["active"], None


def spans(e, started):
    """True for a session that began before the experiment and ended after it.
    It is logged when it ends, so it would land in the 'after' window though
    most of it happened before: the session the experiment was started in is
    exactly this case. grade() excludes the session that triggered ordinary
    advice; an experiment started on request has none, so it is done here."""
    end = float(e.get("_ts") or 0)
    begin = end - float(e.get("duration_s") or 0)
    return begin < started <= end


def stop(project):
    d = _exp_load()
    p = d.get(project) or {}
    a = p.get("active")
    if not a:
        return None
    a["ended"], a["outcome"] = time.time(), "stopped"
    p.setdefault("history", []).append(a)
    p["active"] = None
    _exp_save(d)
    return a


def advance(project, now=None):
    """Grade the active experiment if its window has closed. → the finished
    experiment (with "outcome": kept / dropped / ungraded) or None."""
    import roi_ledger as R
    now = now or time.time()
    d = _exp_load()
    p = d.get(project) or {}
    a = p.get("active")
    if not a:
        return None
    if now - float(a["started"]) < EXP_DAYS * 86400:
        return None                       # the full two weeks, not the first 3 sessions
    rec = next((r for r in R.load_ledger() if r.get("id") == a["ledger_id"]), None)
    hist = [e for e in _project_hist(project) if not spans(e, float(a["started"]))]
    g = R.grade(rec, hist) if rec else {"status": "missing"}
    if g.get("status") == "graded":
        a["before"], a["after"] = g["before"], g["after"]
        a["outcome"] = "kept" if g.get("material") and g["moved"] > 0 else "dropped"
    elif now - float(a["started"]) > EXP_GIVE_UP_DAYS * 86400:
        a["outcome"] = "ungraded"
    else:
        return None
    a["ended"] = now
    p.setdefault("history", []).append(a)
    p["active"] = None
    _exp_save(d)
    return a


def offer(project, now=None):
    """The one experiment to offer now, or None: nothing running, not offered
    in the last week, and a candidate with real room."""
    now = now or time.time()
    p = _exp_load().get(project) or {}
    if p.get("active") or now - float(p.get("offered") or 0) < EXP_OFFER_EVERY_DAYS * 86400:
        return None
    c = candidates(project, now)
    return c[0] if c else None


def mark_offered(project, now=None):
    d = _exp_load()
    d.setdefault(project, {"active": None, "history": []})["offered"] = now or time.time()
    _exp_save(d)


def _fmt(metric, v):
    import roi_ledger as R
    return R.fmt_metric(metric, v)


def action_of(node):
    """The change to try, in the node's own words: the first sentence of its fix
    when that is short, else its title."""
    first = re.split(r"(?<=[.])\s", (node.get("fix") or "").strip(), maxsplit=1)[0]
    return first if 0 < len(first.split()) <= 22 else node["title"].rstrip(".") + "."


def offer_message(project, cand):
    _, node, m, base = cand
    return (f"[CTO] Relay this to the user as CTO's recommendation: open with \"CTO:\" so they "
            f"know it came from the plugin, and always include the concrete fix, never only "
            f"the problem. One change worth trying in {display_name(project)} for two weeks: "
            f"{action_of(node)} Here, {METRIC_WORDS[m]} is {_fmt(m, base)}; CTO will check "
            f"again in two weeks and tell you whether it helped. Want to try it? "
            f"If they say yes, run the token-coach:cto command with \"start experiment "
            f"{node['id']}\", then tell them in one line what you did and how to undo it.")


def result_message(project, a):
    """The result, with the technique named after the opening sentence: a title
    such as "Keep the cache warm; don't cold-restart" would put an alarm word
    in the line the voice rules keep calm."""
    name, title, m = display_name(project), a["title"].rstrip("."), a["metric"]
    if a["outcome"] == "kept":
        return (f"[CTO] Your two-week experiment in {name} worked. "
                f"{METRIC_WORDS[m].capitalize()} went from {_fmt(m, a['before'])} to "
                f"{_fmt(m, a['after'])}, more than normal week-to-week noise. Keep doing it "
                f"({title}); next week CTO will suggest one more change.")
    if a["outcome"] == "dropped":
        return (f"[CTO] Your two-week experiment in {name} is done, with no measurable "
                f"difference here ({_fmt(m, a['before'])} before, {_fmt(m, a['after'])} after). "
                f"CTO has set it down ({title}). Do: nothing; next week it will suggest a "
                f"different change.")
    return (f"[CTO] The experiment in {name} could not be judged: there were too few sessions "
            f"there in four weeks. CTO has closed it ({title}). Do: nothing; it will suggest "
            f"one again when you work there more.")


def digest_lines(days=7, now=None):
    """Up to four plain lines for the weekly digest and email: experiments
    running or finished this week, what has worked, what is set aside."""
    now = now or time.time()
    out = []
    for proj, p in sorted(_exp_load().items()):
        a = p.get("active")
        if a:
            day = int((now - float(a["started"])) / 86400)
            out.append(f"Experiment in {display_name(proj)}: {a['title'].rstrip('.')}, "
                       f"day {day} of {EXP_DAYS}.")
        for h in p.get("history") or []:
            if now - float(h.get("ended") or 0) <= days * 86400 and h.get("outcome") in ("kept", "dropped"):
                verdict = "worked; keep it" if h["outcome"] == "kept" else "made no measurable difference; set down"
                out.append(f"Experiment in {display_name(proj)} finished: "
                           f"{h['title'].rstrip('.')}, {verdict}.")
    ev = load().get("_evidence") or {}
    worked = [f"{n} ({e['user']['wins']})" for n, e in ev.items()
              if e["user"]["wins"] and e["user"]["wins"] >= e["user"]["losses"]]
    aside = [n for n, e in ev.items()
             if e["user"]["n"] >= SET_ASIDE_AFTER and e["user"]["wins"] == 0]
    if worked:
        out.append("Worked for you so far: " + ", ".join(sorted(worked)) + ".")
    if aside:
        out.append("Set aside for now (you already do it, or it changed nothing "
                   "measurable): " + ", ".join(sorted(aside)) + ".")
    return out[:4]


def experiment_cli(args):
    sub = args[1] if len(args) > 1 else "status"
    project = _flag(args, "--project") or project_key(os.getcwd())
    if sub == "start":
        node = args[2] if len(args) > 2 and not args[2].startswith("--") else None
        if not node:
            print("usage: personal.py experiment start <technique> [--project KEY]", file=sys.stderr)
            return 2
        a, err = start(project, node)
        if err:
            print(f"Not started: {err}.")
            return 1
        base = "" if a["baseline"] is None else f" (now {_fmt(a['metric'], a['baseline'])})"
        print(f"Started a two-week experiment in {display_name(project)}: {a['title']}. "
              f"CTO will compare {METRIC_WORDS[a['metric']]}{base} before and after. "
              f"Undo: ask CTO to stop the experiment.")
        return 0
    if sub == "stop":
        a = stop(project)
        print(f"Stopped the experiment: {a['title']}." if a else "No experiment is running here.")
        return 0
    if sub == "candidates":
        for score, n, m, base in candidates(project):
            print(f"{score:.3f}  {n['id']}: {METRIC_WORDS[m]} is {_fmt(m, base)}")
        return 0
    p = _exp_load().get(project) or {}
    a = p.get("active")
    if a:
        days = (time.time() - float(a["started"])) / 86400
        print(f"Running in {display_name(project)}: {a['title']}, day {days:.0f} of {EXP_DAYS}.")
    else:
        print(f"No experiment is running in {display_name(project)}.")
    for h in (p.get("history") or [])[-3:]:
        print(f"  earlier: {h['title']}: {h.get('outcome')}")
    return 0


def _flag(args, name):
    if name in args:
        i = args.index(name)
        return args[i + 1] if i + 1 < len(args) else None
    return None


def main():
    args = sys.argv[1:]
    cmd = args[0] if args and not args[0].startswith("--") else "show"
    project = _flag(args, "--project")
    if cmd == "learn":
        learn()
        return 0
    if cmd == "weights":
        w = weights_for(project)
        print(json.dumps(w, indent=1) if "--json" in args else
              "\n".join(f"{k}: {v}" for k, v in sorted(w.items())))
        return 0
    if cmd == "show":
        return show(project, "--json" in args)
    if cmd == "experiment":
        return experiment_cli(args)
    print("usage: personal.py learn | show [--project KEY] [--json] | weights [--project KEY] [--json]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
