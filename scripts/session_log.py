#!/usr/bin/env python3
"""token-coach SessionEnd hook: append one summary line per session to
~/.claude/token-coach/history.jsonl (the cross-project "supermemory" log that
powers insight nudges and long-term trends).

Runs AFTER the session ends — zero context cost, invisible to the user.
Reads the hook payload on stdin (session_id, transcript_path, reason).
Always exits 0 and prints nothing; a logging failure must never bother anyone.
"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")


HIGH_EFFORT = ("high", "xhigh", "max")


def _usage_row(d):
    """(dedupe key, cost row) for an assistant record that carries usage, else None."""
    if d.get("type") != "assistant":
        return None
    msg = d.get("message") or {}
    u = msg.get("usage") or {}
    model = msg.get("model") or ""
    if not u or model in ("", "<synthetic>"):
        return None
    cc = u.get("cache_creation") or {}
    a5, a1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
    if a5 is None and a1 is None:
        a5, a1 = int(u.get("cache_creation_input_tokens") or 0), 0
    return (msg.get("id") or d.get("uuid"),
            {"model": model,
             "inp": int(u.get("input_tokens") or 0),
             "out": int(u.get("output_tokens") or 0),
             "cr": int(u.get("cache_read_input_tokens") or 0),
             "c5": int(a5 or 0), "c1": int(a1 or 0)})


def subagent_cost(tp, sid, cost_of):
    """Spend in this session's subagents. Claude Code keeps them in separate
    files (<session>/subagents/agent-*.jsonl), which the main transcript never
    contains, so without this CTO cannot see delegation at all."""
    from glob import glob
    total, seen = 0.0, set()
    for path in glob(os.path.join(os.path.dirname(tp), sid, "subagents", "*.jsonl")):
        try:
            fh = open(path, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    row = _usage_row(json.loads(line))
                except ValueError:
                    continue
                if row and row[0] not in seen:
                    seen.add(row[0])
                    total += cost_of(row[1])
    return total


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    tp = data.get("transcript_path") or ""
    if not os.path.isfile(tp):
        return
    from usage_report import cost_of, parse_ts, window_for

    seen = set()
    calls = inp = out = cr = c5 = c1 = 0
    cost = 0.0
    models = {}
    first = last = None
    end_ctx, end_model = 0, ""
    # Phase 1b capability signals (docs/learning-loop-plan.md). Character counts
    # of whole transcript lines are a cheap proxy for tokens: the ratio is what
    # gets graded, and the JSON overhead sits on both sides of it.
    base_ctx = 0                    # smallest main-thread prompt = fixed context
    skill_cost = high_cost = 0.0
    tool_chars = msg_chars = 0
    wakeups = 0
    scheduled = False
    with open(tp, errors="replace") as fh:
        for line in fh:
            if '"type":"user"' in line:
                msg_chars += len(line)
                if '"tool_result"' in line:
                    tool_chars += len(line)
                if not calls and '<scheduled-task' in line:
                    scheduled = True
                continue
            if '"assistant"' not in line:
                continue
            msg_chars += len(line)
            wakeups += line.count('"name":"ScheduleWakeup"')
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            row = _usage_row(d)
            if not row:
                continue
            key, r = row
            if key is not None:
                if key in seen:
                    continue
                seen.add(key)
            ts = parse_ts(d.get("timestamp"))
            if ts:
                first = first or ts
                last = ts
            model = r["model"]
            c = cost_of(r)
            cost += c
            calls += 1
            inp += r["inp"]; out += r["out"]; cr += r["cr"]; c5 += r["c5"]; c1 += r["c1"]
            models[model] = models.get(model, 0.0) + c
            if d.get("attributionSkill"):
                skill_cost += c
            if str(d.get("effort") or d.get("perTurnEffort") or "") in HIGH_EFFORT:
                high_cost += c
            if not d.get("isSidechain"):
                p = r["inp"] + r["cr"] + r["c5"] + r["c1"]
                end_ctx = p + r["out"]
                end_model = model
                if p and (not base_ctx or p < base_ctx):
                    base_ctx = p
    if not calls:
        return
    prompt = inp + cr + c5 + c1
    sid = data.get("session_id") or os.path.basename(tp)[:-len(".jsonl")]
    try:
        sub = subagent_cost(tp, sid, cost_of)
    except Exception:
        sub = 0.0
    entry = {
        "logged_at": datetime.now().isoformat(timespec="seconds"),
        "session_id": sid,
        "project": os.path.basename(os.path.dirname(tp)),
        "reason": data.get("reason"),
        # `cost` and `models` stay main-thread only, as they always were, so
        # windows before and after this change still compare like for like.
        "calls": calls, "cost": round(cost, 4), "out_tokens": out, "prompt": prompt,
        "read_share": round(cr / prompt, 3) if prompt else 0,
        "end_context": end_ctx, "window": window_for(end_model, end_ctx),
        "duration_s": int(last - first) if first and last else 0,
        "models": {k: round(v, 4) for k, v in models.items()},
        "base_context": base_ctx,
        "tool_result_share": round(tool_chars / msg_chars, 3) if msg_chars else 0.0,
        "sub_cost": round(sub, 4),
        "sidechain_share": round(sub / (cost + sub), 3) if cost + sub else 0.0,
        "skill_share": round(skill_cost / cost, 3) if cost else 0.0,
        "high_effort_share": round(high_cost / cost, 3) if cost else 0.0,
        "unattended": bool(scheduled or wakeups),
        "wakeups": wakeups,
    }
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    path = os.path.join(BASE, "history.jsonl")
    with open(path, "a") as f:
        f.write(json.dumps(entry) + "\n")
    try:  # keep the log bounded
        lines = open(path, errors="replace").readlines()
        if len(lines) > 2000:
            with open(path, "w") as f:
                f.writelines(lines[-1500:])
    except OSError:
        pass


REFRESH_EVERY_H = 24


def refresh_knowledge_weights():
    """Fold newly-graded ROI outcomes into the knowledge weights.

    SessionEnd is the right home for this and a scheduled task is the wrong
    one: a scheduled task fires on its interval and sends the full context each
    time (docs: "Why usage climbs in a long session"), whereas this hook runs
    after the session is over and costs zero context tokens. A cadence feature
    that bills the user to stay current would contradict the product.

    Rate-limited to once a day, silent, and never allowed to break session
    logging — the weights are an optimisation, the history is the record.
    """
    stamp = os.path.join(BASE, "knowledge_refresh.json")
    now = datetime.now().timestamp()
    try:
        with open(stamp) as f:
            if now - float(json.load(f).get("ts") or 0) < REFRESH_EVERY_H * 3600:
                return
    except (OSError, ValueError):
        pass
    try:
        import contextlib
        import io as _io
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import knowledge
        with contextlib.redirect_stdout(_io.StringIO()):
            knowledge.learn()
    except Exception:
        return          # a missing or failing graph must never cost a session log
    try:
        with open(stamp, "w") as f:
            json.dump({"ts": now}, f)
    except OSError:
        pass


SYNC_EVERY_S = 86400


def sync_corpus_in_background():
    """Once a day, after the session, check for technique and price updates.

    Detached, so a slow network can never delay the exit. corpus.sync verifies
    the manifest's sha256 and validates every file before writing anything, and
    changes nothing on any failure. It sends nothing about the user: one GET for
    a manifest, and the files only when they changed. Off with `settings sync off`.
    """
    try:
        with open(os.path.join(BASE, "corpus_sync.json")) as f:
            if datetime.now().timestamp() - float(json.load(f).get("checked_at") or 0) < SYNC_EVERY_S:
                return
    except (OSError, ValueError):
        pass
    import subprocess
    subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                   "corpus.py"), "sync"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    try:
        refresh_knowledge_weights()
    except Exception:
        pass
    try:  # did people act on the tips whose window has closed? (proof protocol)
        import adoption
        adoption.sweep(30)
    except Exception:
        pass
    try:  # weekly outcome report, only if the user turned sharing on (off by default)
        import outcomes
        outcomes.send()
    except Exception:
        pass
    try:
        sync_corpus_in_background()
    except Exception:
        pass
    sys.exit(0)
