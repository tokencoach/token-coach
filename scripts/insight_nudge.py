#!/usr/bin/env python3
"""token-coach SessionStart hook: the proactive layer.

Prints AT MOST one short message, at most once per 24h, and only when something
in the usage history is genuinely worth surfacing. Prints NOTHING otherwise;
empty output injects zero tokens. Reads only the tail of the local history log,
never parses transcripts, never touches the network itself (the optional email
send is handed to a detached process).

In priority order:
  first run      what CTO does, and that there is nothing to set up
  cost spike     yesterday cost 2x+ the recent daily average        (on, quiet)
  cold cache     last session ran a big prompt on a cold cache      (on, quiet)
  closed loop    how a graded suggestion turned out, wins and misses (on)
  weekly digest  what moved this week and why, once every 7 days    (on)
                 also emailed, if the user set up email
  recurring task the same task shape 3+ times in 3+ sessions        (on)
  big ending     last session ended at 70%+ of its context window   (on)

Levels: /token-coach:settings on|quiet|off (or TOKEN_COACH_QUIET=1 for off).
"""
import json
import re
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DAY = 86400


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def level():
    if os.environ.get("TOKEN_COACH_QUIET"):
        return "off"
    cfg = jload(os.path.join(BASE, "config.json"), {})
    lv = cfg.get("level")
    if lv in ("on", "quiet", "off"):
        return lv
    return "off" if cfg.get("nudge") is False else "on"


def save(state_path, state):
    try:
        os.makedirs(BASE, mode=0o700, exist_ok=True)
        with open(state_path, "w") as f:
            json.dump(state, f)
    except OSError:
        pass


def weekly_digest():
    """→ (headline, action, what went right) from the digest's own JSON, or None."""
    try:
        out = subprocess.run([sys.executable, os.path.join(HERE, "weekly_digest.py"), "--json"],
                             capture_output=True, text=True, timeout=20).stdout
        d = json.loads(out)
    except Exception:
        return None
    if d.get("empty") or not d.get("headline"):
        return None
    return d["headline"], d.get("action") or "", d.get("went_right") or ""


def email_digest_in_background():
    """If the user set up email, send the same digest. Detached so SMTP can never
    delay the session; mailer.py skips silently when email is off or already sent
    this week."""
    if not (jload(os.path.join(BASE, "config.json"), {}).get("mailer_enabled")
            or os.environ.get("CLAUDE_PLUGIN_OPTION_EMAIL_TO")):
        return
    try:
        subprocess.Popen([sys.executable, os.path.join(HERE, "mailer.py"), "send", "--auto"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass


METRIC_WORDS = {
    "read_share": ("the share of your prompts served from cache", "{:.0%}"),
    "overrun_share": ("the share of sessions running into the context limit", "{:.0%}"),
    "premium_share": ("the share of spend on premium models", "{:.0%}"),
    "cost_per_session": ("cost per session", "${:,.2f}"),
    "base_context": ("the context loaded before you type", None),
    "tool_result_share": ("the share of your sessions that is tool output", "{:.0%}"),
    "sidechain_share": ("the share of spend in subagents", "{:.0%}"),
    "skill_share": ("the share of work done through skills", "{:.0%}"),
    "high_effort_share": ("the share of work at high reasoning effort", "{:.0%}"),
    "cost_per_firing": ("the cost of each scheduled or loop run", "${:,.2f}"),
}
# Cost metrics are API-equivalent dollars: a real bill only for someone paying
# per token. Everyone else hears the change as a percentage.
COST_METRICS = {"cost_per_session", "cost_per_firing"}


def change_words(metric, before, after):
    what, fmt = METRIC_WORDS.get(metric, ("the number it targeted", "{:.2f}"))
    if metric in COST_METRICS:
        try:
            import units
            per_token = units.pays_per_token()
        except Exception:
            per_token = False
        if not per_token and before:
            return f"{what} fell {100 * (before - after) / before:.0f}%"
    if fmt is None:
        import roi_ledger as R
        return f"{what} went from {R.fmt_metric(metric, before)} to {R.fmt_metric(metric, after)}"
    return f"{what} went from {fmt.format(before)} to {fmt.format(after)}"


def closed_loop(state):
    """Report back on the newest graded recommendation not yet reported.

    Closing the loop is what makes advice feel like a conversation rather than
    a stream of instructions, and it reports the misses as plainly as the
    wins. On first run every recommendation already graded is marked as
    reported, so an upgrade never unloads a backlog of old news."""
    try:
        sys.path.insert(0, HERE)
        import roi_ledger as R
        hist, led = R.load_history(), R.load_ledger()
    except Exception:
        return None
    graded = []
    for rec in led:
        try:
            g = R.grade(rec, hist)
        except Exception:
            continue
        if rec.get("kind") == "experiment":
            continue        # experiments report their own result, per project
        if g.get("status") == "graded" and rec.get("id"):
            graded.append((rec, g))
    if "told_grades" not in state:
        state["told_grades"] = [r["id"] for r, _ in graded][-200:]
        return None
    told = set(state["told_grades"])
    for rec, g in sorted(graded, key=lambda x: -float(x[0].get("ts") or 0)):
        if rec["id"] in told:
            continue
        told.add(rec["id"])
        state["told_grades"] = sorted(told)[-200:]
        d = datetime.fromtimestamp(float(rec.get("ts") or 0))
        advice = (rec.get("message") or "the suggestion").strip().rstrip(".")[:90]
        opener = f"[CTO] Closing the loop on the {d:%b} {d.day} suggestion (\"{advice}\"): "
        if g.get("material") and (g.get("moved") or 0) > 0:
            return (opener + f"it helped. Since then "
                    f"{change_words(g.get('metric'), g['before'], g['after'])}. Nothing to do; "
                    f"relay it in one line as good news.")
        return (opener + "no clear change in your numbers since, so CTO does not count it "
                "as a win. Nothing to do; relay it in one line, plainly.")
    return None


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except Exception:
        payload = {}
    # The project this session is in: Claude Code's folder key, the same key
    # history.jsonl records sessions under. Experiments are per project.
    project = (os.path.basename(os.path.dirname(payload.get("transcript_path") or ""))
               or re.sub(r"[^A-Za-z0-9]", "-", payload.get("cwd") or ""))
    # Private before anything else, and even when CTO is switched off: the
    # folder holds numbers derived from transcripts Claude Code keeps at 700.
    try:
        import private
        private.harden(BASE)
    except Exception:
        pass
    lv = level()
    if lv == "off":
        return
    # OpenRouter users: refresh the public model price list once a day, so GPT,
    # DeepSeek, GLM and other models are priced right. No-op for everyone else.
    try:
        import openrouter
        openrouter.refresh(timeout=3)
    except Exception:
        pass
    # Licence: revalidate once a day here (short timeout; hooks never wait on
    # the network), and say once, plainly, when the trial has ended.
    try:
        import entitlement as E
        if E.LICENSING_ENABLED:
            E.validate(timeout=4)
            if not E.check("advisor", network=False)[0]:
                st = jload(os.path.join(BASE, "state.json"), {})
                if not st.get("trial_end_told"):
                    st["trial_end_told"] = time.time()
                    save(os.path.join(BASE, "state.json"), st)
                    print(E.trial_ended_message() + " Relay this to the user in two lines, as CTO, then continue.")
                return
    except Exception:
        pass
    state_path = os.path.join(BASE, "state.json")
    state = jload(state_path, {})
    now = time.time()

    # Team seat: send last week's numbers once (no-op unless this person joined a team).
    try:
        import team
        team.send()
    except Exception:
        pass

    # --- first run: say what CTO does, once, ever ---
    if not state.get("welcomed"):
        state["welcomed"] = now
        state["last_nudge_ts"] = now
        state["last_weekly_ts"] = now      # the first digest comes after a week of data
        save(state_path, state)
        print("[CTO] CTO, your token coach, is active. Tell the user in two short lines, "
              "as CTO: (1) nothing to set up: it measures usage on this machine, "
              "and speaks up only when something is worth it (a risky step, a filling "
              "context, a cooling cache, a technique that fits), holding back 1 tip in 5 "
              "unseen to check the rest help; "
              "(2) ask it anything with `/token-coach:cto`, and "
              "change what it does with `/token-coach:settings`. Do not list other "
              "commands. Then continue with whatever they asked for.")
        return

    if now - state.get("last_nudge_ts", 0) < DAY:
        return

    # --- two weeks in, ask once whether to share counts; never again, off unless they say so ---
    if not state.get("share_asked") and now - state.get("welcomed", now) >= 14 * DAY:
        state["share_asked"] = now
        state["last_nudge_ts"] = now
        save(state_path, state)
        print("[CTO] Tell the user once, as CTO: sharing a weekly count of which tips helped, never "
              "any content, would improve the tips for everyone. It stays off unless they choose. "
              "See the exact report with `/token-coach:settings share`.")
        return

    try:
        with open(os.path.join(BASE, "history.jsonl"), errors="replace") as f:
            lines = f.readlines()[-400:]
    except OSError:
        return
    by_session = {}
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        by_session[e.get("session_id") or e.get("logged_at")] = e
    ents = sorted(by_session.values(), key=lambda e: e.get("logged_at") or "")
    if not ents:
        return

    msg = None
    days = {}
    for e in ents:
        d = (e.get("logged_at") or "")[:10]
        if d:
            days[d] = days.get(d, 0.0) + float(e.get("cost") or 0.0)
    today = datetime.now()
    ystr = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    cutoff = (today - timedelta(days=8)).strftime("%Y-%m-%d")
    y = days.get(ystr, 0.0)
    others = [v for k, v in days.items() if k != ystr and k >= cutoff]
    if y > 1.0 and others and y > 2.0 * (sum(others) / len(others)):
        try:
            import units
            size = f"${y:.2f}, about " if units.pays_per_token() else "about "
        except Exception:
            size = "about "
        msg = (f"[CTO] Yesterday was a bigger day than usual ({size}"
               f"{y / (sum(others) / len(others)):.1f}x your recent daily average). To see "
               f"what drove it: `/token-coach:cto where did yesterday's usage go`.")

    last = ents[-1]
    if not msg and float(last.get("prompt") or 0) > 300_000 and float(last.get("read_share") or 1) < 0.5:
        msg = (f"[CTO] Last session re-read its conversation at full price more than usual "
               f"({100 * float(last.get('read_share') or 0):.0f}% came from cache). Next time: "
               f"`claude --continue` picks a session back up with the cache still useful, and "
               f"replies inside the cache lifetime keep it cheap (an hour on Pro/Max, five "
               f"minutes on an API key).")

    if lv != "on":
        if msg:
            state["last_nudge_ts"] = now
            save(state_path, state)
            print(msg)
        return

    if not msg:
        msg = closed_loop(state)
        save(state_path, state)       # keeps the first-run baseline even when silent

    # --- a finished experiment: kept or set down, against this repo's numbers ---
    if not msg and project:
        try:
            import personal as P
            done = P.advance(project)
            if done:
                msg = P.result_message(project, done)
        except Exception:
            pass

    # --- weekly digest: the automatic version of what used to be a command ---
    if not msg and now - state.get("last_weekly_ts", 0) > 7 * DAY and len(days) >= 4:
        dg = weekly_digest()
        if dg:
            headline, action, went = dg
            msg = (f"[CTO] Weekly digest. Relay it as CTO in two lines, verbatim in substance: "
                   f"{headline} Do: {action}" + (f" Went right: {went}" if went else ""))
            state["last_weekly_ts"] = now
            email_digest_in_background()

    # --- one change at a time: offer the next experiment, at most weekly ---
    if not msg and project:
        try:
            import personal as P
            cand = P.offer(project)
            if cand:
                msg = P.offer_message(project, cand)
                P.mark_offered(project)
        except Exception:
            pass

    # A recurring task shape is the highest-value thing we can say, because the
    # fix compounds: a skill built once stops the re-specifying forever. But it
    # is also the easiest to get wrong, so it fires at most once per shape and
    # only when the scan is confident (3+ times across 3+ distinct sessions).
    # The same scan also feeds the live hook: it caches which repeated shapes run
    # on a premium tier, so a prompt that starts one of them mid-week can be
    # right-sized on the spot. Refreshed at most daily, whether or not a message
    # went out today, so the cache never goes stale behind a busier nudge.
    shapes_path = os.path.join(BASE, "premium_shapes.json")
    cache = jload(shapes_path, {})
    stale = now - float(cache.get("ts") or 0) > 20 * 3600
    cands = []
    if not msg or stale:
        try:
            out = subprocess.run(
                [sys.executable, os.path.join(HERE, "knowledge.py"), "skill-suggest", "--json"],
                capture_output=True, text=True, timeout=20).stdout
            cands = json.loads(out) if out.strip().startswith("[") else []
            save(shapes_path, {"ts": now, "shapes": [
                {k: c.get(k) for k in ("signature", "count", "sessions", "model")}
                for c in cands if c.get("premium")]})
        except Exception:
            cands = []
    if not msg:
        told = set(state.get("told_shapes") or [])
        try:
            from usage_report import WORKHORSE
        except Exception:
            WORKHORSE = "claude-sonnet-5"
        for c in cands[:1]:
            key = "|".join(c.get("signature") or [])
            if not key or key in told:
                continue
            sample = (c.get("sample") or "").replace("\n", " ")[:60]
            if c.get("premium"):
                # Same repeatable shape, run on a premium tier. Reasoning effort is
                # never in the log, so the cheaper run is a graded test, not a
                # promise. The session just started, so switching in place is free.
                tier = (c.get("model") or "a premium model").replace("claude-", "")
                msg = (f"[CTO] You've run the same kind of task {c['count']} times on "
                       f"{tier}, a premium model (\"{sample}...\"). THE FIX: next time, "
                       f"`/model {WORKHORSE}` first (theirs to run; free this early) "
                       f"or a lower reasoning effort; CTO grades whether quality "
                       f"held. Also offer it as a skill (token-coach:cto \"make that a "
                       f"skill\"). Two lines max.")
            else:
                msg = (f"[CTO] You've set up the same kind of task {c['count']} times across "
                       f"{c['sessions']} sessions (\"{sample}...\"). Offer to turn it into a skill "
                       f"so they never explain it again. If they say yes, run the token-coach:cto "
                       f"command with \"make that a skill\", then tell them in one line what you "
                       f"did and how to undo it.")
            told.add(key)
            state["told_shapes"] = sorted(told)[-50:]
            break

    if not msg:
        ec, w = float(last.get("end_context") or 0), float(last.get("window") or 200_000)
        if ec > w:  # older entries logged a 1M session against 200k
            w = 1_000_000.0
        if w and ec > 0.7 * w:
            msg = (f"[CTO] Last session ran long (it ended {100 * ec / w:.0f}% full). Starting "
                   f"unrelated work fresh keeps every turn quick, and `/token-coach:handoff` "
                   f"carries the thread across.")

    if msg:
        state["last_nudge_ts"] = now
        save(state_path, state)
        print(msg)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
