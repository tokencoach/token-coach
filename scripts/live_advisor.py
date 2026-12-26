#!/usr/bin/env python3
"""token-coach live advisor: the mid-session intervention layer.

Runs as a UserPromptSubmit hook. Before each prompt it decides, from the prompt
text and the last API call's real usage, whether anything is worth saying, and
if so injects ONE short directive for Claude to relay. Silence is the default:
a healthy session emits nothing at all.

In priority order:
  1. Ask before an irreversible step, on high-stakes prompts (once per session).
     Checked before anything else and without needing usage data, because the
     first prompt of a session can be the dangerous one.
  2. Caching note every PULSE_EVERY prompts (level "on" only). The caching is
     Claude Code's and automatic; the note says so and never claims it.
  3. Context bands (50/70/85%) and the cold-cache alert, with the fix.
  3b. A second redo in a session ("no, that's not it", the same ask rephrased):
     the fix that prevents the next one, once (scripts/rework.py).
  4. What a high-stakes prompt is missing (success criteria, constraints).
  5. The one technique worth doing for this task, recorded with the metric
     the ROI ledger grades it on and the node it came from.

Levels: on (all of it), quiet (1, the 85% band, cold cache), off (silent;
logging continues). /token-coach:settings on|quiet|off, or TOKEN_COACH_QUIET=1.

Cost honesty: each firing injects ~40-80 tokens of context, and emit() logs
exactly what it injected so CTO's own cost is counted against its savings.
"""
import json
import os
import re
import sys
import time
from glob import glob

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
STATE_DIR = os.path.join(BASE, "session_state")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    # One source of truth for the context window and the premium line, synced
    # from prices.json.
    from usage_report import window_for, is_premium, WORKHORSE
except Exception:
    def window_for(model, ctx=0):
        big = ("fable", "mythos", "opus-5", "opus-4-6", "opus-4-7", "opus-4-8",
               "sonnet-4-6", "sonnet-5", "haiku-5-5", "[1m]")
        w = 1_000_000 if any(b in (model or "").lower() for b in big) else 200_000
        return 1_000_000 if ctx > w else w

    def is_premium(model):
        return any(b in (model or "").lower() for b in ("opus", "fable", "mythos"))

    WORKHORSE = "claude-sonnet-5"
# Below this, `/model` in place is near free; above it, switching re-sends the
# whole context uncached at the new model's write price, so a handoff to a fresh
# session is the cheaper way down a tier.
SWITCH_IN_PLACE_MAX = 50_000

BANDS = (85, 70, 50)          # highest first
# The holdout (docs/proof-protocol.md): 1 in 5 graded tips is drawn, logged as
# "held" and not shown, so "did the advice work" can be answered against what
# happened without it. Never a safety ask, never the high-stakes missing-parts
# check, never advice with no metric. Off with `/token-coach:settings holdout off`.
HOLDOUT_RATE = 0.20
QUIET_BANDS = (85,)           # the only band that is a money alert on its own
PULSE_EVERY = 10              # prompts between caching notes
# Every advisory must (a) name CTO as the source and (b) carry the fix, not
# just the diagnosis. A cost note without a remedy is a complaint.
ATTRIB = ("[CTO] Relay this to the user as CTO's recommendation: open with "
          "\"CTO:\" so they know it came from the plugin, and always include the "
          "concrete fix, never only the problem.")
ASK = ("[CTO] ASK BEFORE PROCEEDING. Relay this to the user as CTO, opening with "
       "\"CTO:\".")
COLD_CACHE_PROMPT_MIN = 150_000
COLD_CACHE_SHARE = 0.40
MAX_FIRINGS = 4               # ceiling per session for everything except the safety ask
REWORK_AFTER = 2             # redos in a session before CTO names the fix (once)
MAX_TECH = 2                  # technique nudges per session (sub-cap under MAX_FIRINGS)
TECH_MIN_SCORE = 4.0          # resolver fit below this is not worth interrupting for
TECH_MIN_PROMPT = 40          # don't nudge on "yes"/"thanks"-length prompts
SAFETY_MIN_PROMPT = 12        # "drop prod db" is short; "ok" is not a task
# Ask, then act (docs/acting.md). On "on", a fix CTO can carry out is offered as
# a yes/no question and done on yes; built-in commands only the user can run
# (/compact, /clear, /model) are named as theirs. Every action is reported with
# how to undo it. "quiet" keeps advice but never acts.
ACTED = ("If they say yes, do it, then tell them in one line what you did and how "
         "to undo it.")
# Which missing prompt parts are worth interrupting a high-stakes task for, most
# valuable first. "role" is left out on purpose: inside Claude Code the role is
# the agent itself, so asking for one is noise. The on-demand check still
# scores all of RCTCO; only the automatic one is this selective.
AUTO_PARTS = ("success criteria", "constraint", "context", "output", "examples")
# The same parts, asked the way a colleague would ask (docs/problem-and-voice.md).
AUTO_QUESTIONS = {
    "success criteria": "How will we know it worked?",
    "constraint": "What must it leave alone?",
    "context": "What does it need to know that isn't in the files?",
    "output": "What should the result look like?",
    "examples": "Is there an example of what good looks like?",
}


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def level():
    """on | quiet | off. The legacy {"nudge": false} still means off."""
    if os.environ.get("TOKEN_COACH_QUIET"):
        return "off"
    cfg = jload(os.path.join(BASE, "config.json"), {})
    lv = cfg.get("level")
    if lv in ("on", "quiet", "off"):
        return lv
    return "off" if cfg.get("nudge") is False else "on"


def find_transcript(data):
    tp = data.get("transcript_path")
    if tp and os.path.isfile(tp):
        return tp
    cwd = data.get("cwd") or os.getcwd()
    proj = os.path.join(os.path.expanduser("~"), ".claude", "projects",
                        re.sub(r"[^A-Za-z0-9]", "-", cwd))
    sid = data.get("session_id")
    if sid:
        cand = os.path.join(proj, f"{sid}.jsonl")
        if os.path.isfile(cand):
            return cand
    files = glob(os.path.join(proj, "*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def last_usage(path):
    """Last main-thread assistant usage. Read only the tail, stay fast."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 262_144))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, ValueError):
        return None
    for line in reversed(lines):
        if '"usage"' not in line or '"assistant"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        u = msg.get("usage")
        model = msg.get("model") or ""
        # <synthetic> entries (local-command echoes) carry all-zero usage and
        # would read as an empty context, so skip them
        if not u or model in ("", "<synthetic>"):
            continue
        if any(int(u.get(k) or 0) for k in
               ("input_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens", "output_tokens")):
            return model, u
    return None


def save_state(path, state):
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(path, "w") as f:
            json.dump(state, f)
        files = sorted(glob(os.path.join(STATE_DIR, "*.json")), key=os.path.getmtime)
        for old in files[:-200]:      # keep the state dir bounded
            os.remove(old)
    except OSError:
        pass


def resolve_prompt(text, project=None):
    """Run the prompt through the resolver's documented CLI contract (like
    mcp_server.py) and return its JSON: stakes, the irreversible-step asks, the
    required prompt parts that are missing, and the ranked techniques. Never
    imports knowledge.py internals; never raises; about 20 ms."""
    try:
        import subprocess
        kpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge.py")
        cmd = [sys.executable, kpath, "resolve", text[:500], "--json"]
        if project:
            cmd += ["--project", project]     # rank by what worked in this repo
        r = subprocess.run(cmd,
                           capture_output=True, text=True, timeout=6)
        if r.returncode != 0 or not r.stdout.strip().startswith("{"):
            return None
        return json.loads(r.stdout)
    except Exception:
        return None


def price_of(model, prompt=0):
    """(input $/MTok, cache-read multiplier) from the one price table, so this
    hook can never disagree with the report. Falls back only if it cannot load."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import usage_report as U
        return U.price_at(model, prompt)[0], U.cache_read_x(model)
    except Exception:
        return 3.0, 0.1


def emit(text):
    # Log what this injection cost. We emit it, so we can measure it exactly,
    # and the net-ROI line is only honest if our own cost is counted.
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(os.path.join(BASE, "usage.jsonl"), "a") as f:
            f.write(json.dumps({"ts": time.time(), "feature": "hook",
                                "tokens": max(1, len(text) // 4)}) + "\n")
    except OSError:
        pass
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": text}}))


def held_back(sid, key, metric):
    """Is this tip drawn into the holdout? Deterministic per (session, tip): the
    session id is random, so the draw is too, and a test can reproduce it. A
    held tip is spent for the session like a shown one, or the next prompt would
    redraw it and the held arm would quietly become "shown a little later"."""
    if not metric or metric == "none" or key.startswith("ask:") or key == "gaps":
        return False
    if os.environ.get("TOKEN_COACH_NO_HOLDOUT"):
        return False
    if jload(os.path.join(BASE, "config.json"), {}).get("holdout") is False:
        return False
    import hashlib
    h = hashlib.sha256(f"{sid}:{key}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 2 ** 32 < HOLDOUT_RATE


TIRED_SESSIONS = 3            # shown in this many sessions, never acted on: rest it
TIRED_DAYS = 30               # ...counted over this window, so a rested tip returns


def tired(key, now=None):
    """Has this technique been shown, and ignored, often enough to rest? Learned
    on the founder's own install: one prompt tip was shown in 79 sessions in
    60 days, word for word, and acted on twice. Repeating advice someone keeps
    passing over is nagging, and it buries the tips that do land. So: shown
    (not held back) in TIRED_SESSIONS or more sessions within TIRED_DAYS, and
    none of those showings recorded as acted on, means stay quiet. It comes back
    by itself once the older showings fall out of the window."""
    now = now or time.time()
    since = now - TIRED_DAYS * 86400
    shown = {}
    try:
        with open(os.path.join(BASE, "ledger.jsonl")) as f:
            for line in f:
                if f'"{key}"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("key") == key and r.get("arm") != "held" and float(r.get("ts") or 0) >= since:
                    shown[r.get("id")] = r.get("session_id")
    except OSError:
        return False
    if len(set(shown.values())) < TIRED_SESSIONS:
        return False
    try:
        with open(os.path.join(BASE, "adoption.jsonl")) as f:
            for line in f:
                try:
                    a = json.loads(line)
                except Exception:
                    continue
                if a.get("id") in shown and a.get("adopted"):
                    return False
    except OSError:
        pass
    return True


def record(key, sid, msg, metric, node=None, arm=None):
    """Log the recommendation so the ROI ledger can grade whether it changed
    anything. Advice with no cost metric is not logged as a saving candidate."""
    if metric == "none":
        return
    try:
        import subprocess
        kind = "technique" if key.startswith("tech:") else "cache" if key == "cold" else "context"
        argv = ["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "roi_ledger.py"),
                "record", "--kind", kind, "--metric", metric, "--session", str(sid),
                # log the advice itself, not the relay instructions wrapped around it
                "--message", msg.replace(ATTRIB, "").split("THE FIX")[0].strip()[:200]]
        if node:
            argv += ["--node", node]
        if arm:
            argv += ["--arm", arm]
        argv += ["--key", key]
        subprocess.run(argv, capture_output=True, timeout=5)
    except Exception:
        pass


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    lv = level()
    if lv == "off":
        return

    path = find_transcript(data)
    sid = data.get("session_id") or (os.path.basename(path)[:-len(".jsonl")] if path else None)
    if not sid:
        return
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(sid))[:128]   # it becomes a file name
    spath = os.path.join(STATE_DIR, f"{sid}.json")
    state = jload(spath, {})
    fired = set(state.get("fired") or [])
    n = int(state.get("prompts") or 0) + 1
    state["prompts"] = n
    save_state(spath, state)      # persist every prompt, or the counter never advances
    pct = 0.0

    def fire(key, msg, metric=None, node=None):
        fired.add(key)
        if key.startswith("ctx"):
            # every lower band is already crossed: spend them, don't queue them
            # up to fire one-per-prompt on the way down
            fired.update(f"ctx{b}" for b in BANDS if pct >= b)
        state["fired"] = sorted(fired)
        save_state(spath, state)
        if held_back(sid, key, metric):
            record(key, sid, msg, metric, node, arm="held")
            return          # silent this prompt: the counterfactual is "said nothing"
        if metric:
            record(key, sid, msg, metric, node, arm="fired")
        emit(msg)

    # ---- 1. irreversible step: before everything, at every level but off ----
    ptext = (data.get("prompt") or "").strip()
    redo = None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import rework
        redo = rework.detect(ptext, state.get("prev_words"))
        if ptext and not ptext.startswith(("<", "/")):
            state["prev_words"] = rework.word_hashes(ptext)
            if redo:
                state["reworks"] = int(state.get("reworks") or 0) + 1
            save_state(spath, state)
            rework.log(redo)
    except Exception:
        redo = None
    proj = os.path.basename(os.path.dirname(data.get("transcript_path") or "")) or None
    r = resolve_prompt(ptext, proj) if len(ptext) >= SAFETY_MIN_PROMPT else None
    if r and r.get("stakes") == "crucial":
        for a in r.get("ask_before_proceeding") or []:
            if a.get("id") != "human-in-the-loop" or f"ask:{a['id']}" in fired:
                continue
            mode = str(data.get("permission_mode") or "")
            unguarded = {"bypassPermissions": "bypass", "auto": "auto", "dontAsk": "don't-ask",
                         "acceptEdits": "accept-edits"}.get(mode)
            note = (f" This session is in {unguarded} mode, so Claude Code itself may not "
                    f"stop to ask: say so in your question." if unguarded else "")
            fire(f"ask:{a['id']}",
                 f"{ASK} This task includes a step that can't be undone "
                 f"(\"{a.get('trigger', '')}\"). Before that step runs, ask the user: "
                 f"\"{a.get('question', '')}\" Everything before it can go ahead. Do not "
                 f"run that step until they answer; reading and preparing are fine.{note}")
            return

    # ---- everything below is the trial, then Pro; the pause above stays free ----
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import entitlement
        if not entitlement.allowed("advisor"):
            return
    except Exception:
        pass

    # ---- usage-dependent checks ----
    found = last_usage(path) if path else None
    prompt, read_share, model, ctx, window = 0, 1.0, "", 0, 200_000
    if found:
        model, u = found
        g = lambda k: int(u.get(k) or 0)
        prompt = g("input_tokens") + g("cache_read_input_tokens") + g("cache_creation_input_tokens")
        ctx = prompt + g("output_tokens")
        window = window_for(model, ctx)
        pct = 100.0 * ctx / window
        read_share = (g("cache_read_input_tokens") / prompt) if prompt else 1.0

        # ---- 2. caching note: honest about whose saving it is ----
        if lv == "on" and n % PULSE_EVERY == 0:
            cr = g("cache_read_input_tokens")
            price, crx = price_of(model, cr + g("input_tokens") + g("cache_creation_input_tokens"))
            saved = cr * (1.0 - crx) * price / 1e6
            if saved >= 0.05:
                try:
                    import units
                    per_token = units.pays_per_token()
                except Exception:
                    per_token = False
                if per_token:
                    worth = (f"came back at a fraction of the price (${cr*crx*price/1e6:.2f} "
                             f"instead of ${cr*price/1e6:.2f})")
                else:
                    # a subscriber pays a flat fee: the saving is headroom, not dollars
                    worth = (f"came back about {100 * (1 - crx):.0f}% cheaper than a fresh "
                             f"read, which on a plan means more work before the usage limits")
                emit(f"{ATTRIB} Your cache is doing its job: this turn {cr/1e6:.1f}M tokens "
                     f"{worth}, thanks to Claude Code's automatic caching. THE FIX to keep "
                     f"it that way: stay in this session. Report in one line, then continue.")
                return

    if len([k for k in fired if not k.startswith("ask:")]) >= MAX_FIRINGS:
        return

    # ---- 3. context bands and cold cache ----
    if found:
        k_used, k_win = ctx // 1000, window // 1000
        for band in BANDS:
            if pct < band or f"ctx{band}" in fired:
                continue
            if lv == "quiet" and band not in QUIET_BANDS:
                break
            if band >= 85:
                if lv == "on":
                    msg = (f"{ATTRIB} This thread has done a lot of work, and the context "
                           f"window is {pct:.0f}% full ({k_used}k of {k_win}k). THE FIX: offer "
                           f"to write the handoff note now, so the next part starts clean. If "
                           f"they say yes, run the token-coach:handoff command yourself, then "
                           f"give them the line `Read HANDOFF.md and continue: <task>` and say "
                           f"`/clear` is theirs to run. Two lines max, then carry on.")
                else:
                    msg = (f"{ATTRIB} This thread has done a lot of work, and the context "
                           f"window is {pct:.0f}% full ({k_used}k of {k_win}k). THE FIX: a clean "
                           f"handoff keeps the next part quick: `/token-coach:handoff`, then "
                           f"`/clear`. Two lines max, then carry on.")
            elif band >= 70:
                msg = (f"{ATTRIB} Good progress; the context window is {pct:.0f}% full "
                       f"({k_used}k of {k_win}k). THE FIX: when this step wraps up, `/compact` "
                       f"keeps the thread light (it is theirs to run), or a handoff and `/clear` "
                       f"if the next task is unrelated. One line, then carry on with their "
                       f"request.")
            else:
                msg = (f"{ATTRIB} Halfway through the context window ({pct:.0f}%) and going "
                       f"fine. THE FIX: if the next step is a wide search or reading many files, "
                       f"offer to hand it to the scout subagent at low effort, which works in its own context "
                       f"and returns a short summary. If they say yes, do it that way. One line, "
                       f"then continue.")
            fire(f"ctx{band}", msg, metric="overrun_share")
            return

        if prompt > COLD_CACHE_PROMPT_MIN and read_share < COLD_CACHE_SHARE and "cold" not in fired:
            fire("cold",
                 f"{ATTRIB} This turn re-read the conversation at full price: only "
                 f"{read_share*100:.0f}% of a {prompt//1000}k prompt came from cache, where "
                 f"usually most of it does. THE FIX: replies inside the cache lifetime keep it "
                 f"cheap (an hour on a Pro/Max plan, five minutes on an API key or usage "
                 f"credits, and each reply resets the clock); after a longer break, "
                 f"`claude --continue` picks the session back up. Give that in two lines, "
                 f"then continue.",
                 metric="read_share")
            return

    # ---- 3b. a redo: the second one in a session names the fix, once ----
    if lv == "on" and redo and int(state.get("reworks") or 0) >= REWORK_AFTER \
            and "rework" not in fired:
        try:
            kind, fix = rework.fix_for(ptext)
        except Exception:
            kind, fix = None, None
        if fix:
            fire("rework",
                 f"{ATTRIB} This looks like another redo of the last answer, and each redo "
                 f"re-sends the whole conversation. THE FIX: {fix}. Offer to do that now in "
                 f"one line, then continue with their request.")
            state["rework_fix"] = kind
            save_state(spath, state)
            return

    if lv != "on" or not r:
        return

    # ---- 4. what a high-stakes prompt is missing ----
    by_part = {m.get("part"): m for m in r.get("required_missing") or []}
    missing = [by_part[p] for p in AUTO_PARTS if p in by_part][:2]
    if r.get("stakes") == "crucial" and missing and "gaps" not in fired:
        qs = " and ".join(f"\"{AUTO_QUESTIONS.get(m['part'], m['question'])}\""
                          for m in missing)
        fire("gaps",
             f"{ATTRIB} This one looks important, so a couple of quick answers now can "
             f"save a redo. THE FIX: before starting, ask the user {qs}, unless earlier "
             f"messages in this conversation already answer it. One short message, then "
             f"continue.")
        return

    # ---- 4b. a task they keep repeating, run on a premium model: right-size it ----
    # The SessionStart scan caches which recurring shapes ran on a premium tier.
    # A hook cannot change the model, so CTO proposes the move and the user makes
    # it: in place while the context is small, through a handoff once it is not.
    sig = "|".join(r.get("signature") or [])
    if sig and found and "rightsize" not in fired and is_premium(model):
        shapes = jload(os.path.join(BASE, "premium_shapes.json"), {}).get("shapes") or []
        hit = next((x for x in shapes if "|".join(x.get("signature") or []) == sig), None)
        if hit:
            if ctx < SWITCH_IN_PLACE_MAX:
                fix = (f"suggest `/model {WORKHORSE}` before starting (theirs to run; near "
                       f"free at this context size) or a lower reasoning effort.")
            else:
                fix = (f"offer a handoff. If they say yes, run token-coach:handoff, then give "
                       f"them `/clear`, `/model {WORKHORSE}` and the filled-in `Read HANDOFF.md "
                       f"and continue: <task>`; switching in place re-sends {ctx // 1000}k "
                       f"tokens uncached.")
            fire("rightsize",
                 f"{ATTRIB} They have run this kind of task {hit.get('count', 3)} times on "
                 f"{model.replace('claude-', '')}, a premium model. THE FIX: {fix} CTO grades "
                 f"whether quality held. Two lines max, then carry on.",
                 metric="premium_share")
            return

    # ---- 5. the one technique worth doing, graded on its own metric ----
    tech_count = sum(1 for k in fired if k.startswith("tech:"))
    cfg_min = jload(os.path.join(BASE, "config.json"), {}).get("nudge_min_score")
    min_score = float(cfg_min) if cfg_min is not None else TECH_MIN_SCORE
    rel = r.get("relevant") or []
    if len(ptext) >= TECH_MIN_PROMPT and tech_count < MAX_TECH and rel:
        top = rel[0]
        if top.get("fix") and float(top.get("score") or 0) >= min_score \
                and f"tech:{top['id']}" not in fired and not tired(f"tech:{top['id']}"):
            fire(f"tech:{top['id']}", f"{ATTRIB} For this task, one thing is worth "
                 f"doing: {top['fix']} If it is something you can do in this session "
                 f"(delegate to a subagent, write or edit a file, run a command), offer to "
                 f"do it. {ACTED}",
                 metric=top.get("metric") or "cost_per_session", node=top["id"])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
