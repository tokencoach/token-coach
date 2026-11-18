#!/usr/bin/env python3
"""Voice lint: the mechanical half of CTO's voice checklist (docs/problem-and-voice.md).

It checks what a user will actually read: the relay instructions CTO wraps
around a message for Claude ("Relay this to the user as CTO...", "One line,
then continue.") are stripped first.

  M1 calm opening    the first sentence carries no alarm or blame words
  M2 no blame        no "you wasted / you paid / you forgot" constructions
  M3 no shouting     no capitalised words beyond a short allowlist
  M4 one action      at most one fix, and at most three steps in it
  M5 short           60 words or fewer
  M6 honest credit   never credits CTO with a saving ("CTO saved", "saved you")
  M7 a next step     says what to do (a fix, a command, a question), or is
                     tagged "positive", where the point is the reassurance

The safety ask (kind "safety") is exempt from M1 and may use its fixed
capitalised marker: before an irreversible step, urgency is the right tone.

The other half of the checklist (leads with what is fine, offers rather than
orders, credits the user, closes loops, ends on what went right) needs
judgement and lives in the doc.

  voice_lint.py FILE.jsonl     lines of {"id", "text", "kind"?}
  voice_lint.py --text "..."   one message
Exit 1 when any message fails.
"""
import json
import re
import sys

RELAY = [
    r"\[CTO\] ASK BEFORE PROCEEDING\. Relay this to the user as CTO, opening with \"CTO:\"\.",
    r"\[CTO\][^.]*?(?:never only the problem\.|opening with \"CTO:\"\.)",
    r"\[CTO\] (?:Weekly digest\.)?[^.]*?verbatim in substance:",
    r"\[CTO\]",
    r"Do not run that step until they answer; reading and preparing are fine\.",
    r"(?:One line|Two lines max|One short message|Report in ONE line|Give all three steps)"
    r"[^.]*?(?:continue|carry on)[^.]*\.",
    r"\(give this, not just the diagnosis\)",
    r"Do not list other commands\.[^.]*\.",
    r"CTO, your token coach, is active\. Tell the user in two short lines, as CTO:",
    r"If they say yes,[^.]*\.",
    r"then tell them in one line what you did and how to undo it\.",
    r"If it is something you can do in this session \([^)]*\), offer to do it\.",
]
ALARM = re.compile(r"\b(burn\w*|wast\w*|wrong|blow\w*|bleed\w*|danger\w*|warning|urgent|"
                   r"alarm\w*|overpa\w*|cold|spik\w*|expensive)\b|!", re.I)
BLAME = re.compile(r"\byou (?:wasted|paid|forgot|burned|burnt|are wasting|should have|failed)\b"
                   r"|\byour fault\b", re.I)
CAPS_OK = {"CTO", "API", "MCP", "RCTCO", "JSON", "CLI", "MP4", "PDF", "HANDOFF", "MD",
           "ASK", "BEFORE", "PROCEEDING", "THE", "FIX", "OK", "TTL", "LLM", "CI", "PR",
           "CSV", "YAML", "URL", "UI", "TOON", "SQL", "HTML", "ID"}
CREDIT = re.compile(r"\bCTO (?:has )?saved\b|\bsaved you\b|\bwe saved\b", re.I)
NEXT = re.compile(r"THE FIX|\bDo:|`[^`]+`|\bask the user\b|\?|\b(?:run|use|try|start|stay|"
                  r"send|clear|compact|resume|keep|check|hand off|add|ask|pair|give|route|"
                  r"move|press|install|build|compare|write|put|wrap|have|reserve|pick|set|"
                  r"open|split|switch|delegate|paste|let|cut|drop|name|turn|see|find|look|act|plan)\b", re.I)


def user_part(text):
    t = text or ""
    for rx in RELAY:
        t = re.sub(rx, " ", t)
    return re.sub(r"\s+", " ", t).strip()


def check(text, kind=""):
    t = user_part(text)
    fails = []
    first = re.split(r"(?<=[.?])\s", t, maxsplit=1)[0] if t else ""
    if kind != "safety" and ALARM.search(first):
        fails.append(f"M1 alarm in the opening: '{ALARM.search(first).group(0)}'")
    if BLAME.search(t):
        fails.append(f"M2 blame: '{BLAME.search(t).group(0)}'")
    # code spans and file names (CLAUDE.md) are not emphasis
    plain = re.sub(r"`[^`]*`", " ", t)
    plain = re.sub(r"\b[A-Z][A-Z0-9_-]*\.[a-z]{1,5}\b", " ", plain)
    caps = [w for w in re.findall(r"\b[A-Z]{2,}\b", plain) if w not in CAPS_OK]
    if caps:
        fails.append(f"M3 shouting: {', '.join(sorted(set(caps)))}")
    steps = len(re.findall(r"\(\d\)", t))
    if t.count("THE FIX") > 1 or steps > 3:
        fails.append("M4 more than one fix, or more than three steps")
    words = len(t.split())
    if words > 60:
        fails.append(f"M5 {words} words (60 max)")
    if CREDIT.search(t):
        fails.append(f"M6 credits CTO with a saving: '{CREDIT.search(t).group(0)}'")
    if kind != "positive" and not NEXT.search(t):
        fails.append("M7 no next step")
    return t, fails


def main():
    args = sys.argv[1:]
    if args[:1] == ["--text"]:
        items = [{"id": "text", "text": " ".join(args[1:])}]
    elif args:
        items = [json.loads(l) for l in open(args[0]) if l.strip()]
    else:
        print(__doc__)
        return 2
    bad = 0
    for it in items:
        t, fails = check(it.get("text") or "", it.get("kind", ""))
        bad += bool(fails)
        mark = "FAIL" if fails else "pass"
        print(f"{mark}  {it.get('id')}: {'; '.join(fails) if fails else 'ok'}")
        if "-v" in args:
            print(f"      reads: {t[:160]}")
    print(f"\n{len(items) - bad}/{len(items)} pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
