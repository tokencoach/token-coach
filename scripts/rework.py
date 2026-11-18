#!/usr/bin/env python3
"""CTO: notice a redo, and name the fix that prevents the next one.

Not a redo: a bare "try again" (usually after an API error) and an exact repeat
(a retry or a scheduled job).

A redo is the most expensive turn there is: the whole context is re-sent to
produce an answer that replaces one already paid for. Two signals mark one,
read from the prompt alone:

  correction  the prompt opens by rejecting the last answer ("no, that's not
              what I meant", "still failing", "same error", "you ignored ...")
  rephrase    the prompt says nearly the same thing as the one before it

Detection is deterministic and local. Previous prompts are never stored as
text: only hashes of their words, enough to measure overlap.

The fix depends on what the redo looks like:
  "still failing" / "same error"  -> agree how it will be checked first
  no file, link or example named  -> point Claude at the source
  otherwise                       -> say what right looks like, or plan first

Counts per day go to ~/.claude/token-coach/rework.json so the weekly report can
show whether redos fall after the advice (item 11, deliverable 3).
"""
import hashlib
import json
import os
import re
import time

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
LOG = os.path.join(BASE, "rework.json")

CORRECTION = re.compile(
    r"^\s*(no+[,.!]|no+\s*$|nope\b|wrong\b|not (quite|right|that|it|what i)|that'?s (not|wrong|still)|"
    r"this is (not|wrong|still)|it'?s (still|not)|still (not|broken|failing|wrong|the same|doesn'?t|isn'?t|getting)|"
    r"same (error|issue|problem|thing|result)|(it )?(didn'?t|doesn'?t|did not|does not) work|"
    r"you (missed|ignored|forgot|broke|didn'?t)|that'?s not what|"
    r"not what i (meant|asked|wanted)|i (said|asked for|meant)\b)", re.I)
STILL = re.compile(r"\b(still|same (error|issue|problem|result)|again|keeps? (failing|breaking|happening))\b", re.I)
POINTER = re.compile(r"(/[\w.-]+\.\w{1,5}\b|\b[\w-]+\.(py|js|ts|tsx|jsx|md|json|ya?ml|html|css|sql|go|rs|java|rb|php)\b|"
                     r"https?://|\bfor example\b|\be\.g\.|\blike this\b|```)", re.I)
WORD = re.compile(r"[a-z0-9']{3,}")
STOP = {"the", "and", "for", "that", "this", "with", "you", "can", "please", "not", "but", "now",
        "just", "are", "was", "have", "has", "what", "its", "it's", "from", "into", "then", "also"}
REPHRASE_MIN_WORDS = 8
REPHRASE_OVERLAP = 0.7


def word_hashes(text):
    words = {w for w in WORD.findall((text or "").lower()) if w not in STOP}
    return sorted(hashlib.sha256(w.encode()).hexdigest()[:10] for w in words)


def detect(text, prev_hashes=None):
    """-> 'correction', 'rephrase' or None for one prompt."""
    t = (text or "").strip()
    if not t or t.startswith(("<", "/", "[Request interrupted")):
        return None
    if CORRECTION.search(t):
        return "correction"
    now = set(word_hashes(t))
    prev = set(prev_hashes or [])
    # an identical prompt is a retry after an error or a scheduled job, not a redo
    if now != prev and len(now) >= REPHRASE_MIN_WORDS and len(prev) >= REPHRASE_MIN_WORDS:
        overlap = len(now & prev) / min(len(now), len(prev))
        if overlap >= REPHRASE_OVERLAP:
            return "rephrase"
    return None


def fix_for(text):
    """The one fix that fits this redo. Gap + fix, no lecture."""
    t = text or ""
    if STILL.search(t):
        return ("still-failing",
                "before changing anything else, agree how the fix will be checked: run the "
                "failing test or reproduce the error first, and only call it done when that "
                "check passes")
    if not POINTER.search(t):
        return ("point-at-source",
                "point Claude at the source instead of describing it again: the file path, the "
                "doc link, or one example of the output that would be right")
    return ("say-what-right-is",
            "say in one line what a right answer looks like, or ask for a short plan first: "
            "correcting a plan is cheaper than correcting the work")


def log(kind):
    """Count prompts and redos per day. Counts only; no text."""
    try:
        d = json.load(open(LOG)) if os.path.exists(LOG) else {}
    except (OSError, ValueError):
        d = {}
    day = time.strftime("%Y-%m-%d")
    row = d.setdefault(day, {"prompts": 0, "reworks": 0})
    row["prompts"] += 1
    if kind:
        row["reworks"] += 1
    for old in sorted(d)[:-60]:      # keep about two months
        d.pop(old, None)
    try:
        os.makedirs(BASE, exist_ok=True)
        tmp = LOG + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, LOG)
    except OSError:
        pass


def rate(days=7):
    """-> (reworks, prompts) over the last `days` days."""
    try:
        d = json.load(open(LOG))
    except (OSError, ValueError):
        return 0, 0
    cut = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    rows = [v for k, v in d.items() if k > cut]
    return sum(r.get("reworks", 0) for r in rows), sum(r.get("prompts", 0) for r in rows)


if __name__ == "__main__":
    import sys
    rw, pr = rate(int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 7)
    print(f"Redos: {rw} of {pr} prompts" + (f" ({100 * rw / pr:.0f}%)" if pr else ""))
