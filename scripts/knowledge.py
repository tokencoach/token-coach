#!/usr/bin/env python3
"""CTO knowledge engine — the defensible coaching layer.

A file-based knowledge GRAPH (not a running graph DB, which would tax every
session's context) plus a DETERMINISTIC resolver. Nodes are best-practice cards
grounded in Anthropic's public canon — the same material the certification
courses are built from — each with a real citation. The resolver picks what is
relevant to an objective from the objective text + the user's own measured
profile, names what is missing, and asks the five questions that specify a
prompt.

Three layers, matching the plugin's shipped-vs-local split:
  * graph.json (shipped, versioned)                — the nodes + edges + sources
  * ~/.claude/token-coach/knowledge_local.json     — nodes the user taught via
                                                     /token-coach:cto learn (local)
  * ~/.claude/token-coach/knowledge_weights.json   — per-user OUTCOME weights,
                                                     learned from the ROI ledger

The outcome-weighted overlay + the user's private history is the part a cloner
cannot copy: the nodes cite public docs, but which best-practice actually moved
THIS user's graded numbers is earned, local, and never shipped.

Commands:
  resolve <objective...>   ranked relevant nodes + gaps + the 5 prompt questions
  prompt-design <prompt>   score a raw prompt against the 5 parts; list what's missing
  skill-suggest            scan history for a recurring task worth making a skill
  learn                    fold ROI-graded outcomes into per-user node weights
  graph                    render the corpus (deterministic; hot nodes marked)
Add --json to resolve / prompt-design / skill-suggest for structured output.

Entirely local. No network.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import corpus  # noqa: E402  (the schema and the loader live there, shared with sync)

BASE = os.path.join(os.path.expanduser("~"), ".claude", "token-coach")
GRAPH_PATH = os.path.join(HERE, "..", "skills", "token-optimization", "knowledge", "graph.json")

# What each recommendation is graded on, so the ROI ledger can say whether it
# worked. A node can override with its own "metric"; graph.json can override
# this map with "domain_metric". "none" means no cost metric can judge it (a
# verification habit may cost more tokens and still be right): it is still
# advised, but never counted as a saving or a loss.
DOMAIN_METRIC = {"caching": "read_share", "context": "overrun_share",
                 "model": "premium_share", "verification": "none"}
DEFAULT_METRIC = "cost_per_session"


def metric_for(node, graph=None):
    if node.get("metric"):
        return node["metric"]
    dm = dict(DOMAIN_METRIC)
    dm.update((graph or {}).get("domain_metric") or {})
    return dm.get(node.get("domain"), DEFAULT_METRIC)


LOCAL_NODES = os.path.join(BASE, "knowledge_local.json")
WEIGHTS_PATH = os.path.join(BASE, "knowledge_weights.json")

WEIGHT_MIN, WEIGHT_MAX = 0.5, 2.0
BUMP, DECAY = 1.15, 0.9

DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
COP, GRN, AMB = "\033[38;5;173m", "\033[32m", "\033[33m"


# ------------------------------------------------------------------ loading
def jload(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_graph():
    # The bundled graph, or the synced one when it is newer and still validates.
    g, _src = corpus.load_best("graph.json")
    if not g:
        return None
    # merge user-taught nodes (local overlay); local ids override shipped ones
    local = jload(LOCAL_NODES, {})
    if isinstance(local, dict) and local.get("nodes"):
        by_id = {n["id"]: n for n in g["nodes"]}
        for n in local["nodes"]:
            if n.get("id"):
                n["_local"] = True
                by_id[n["id"]] = n
        g["nodes"] = list(by_id.values())
        g.setdefault("edges", []).extend(local.get("edges", []))
    return g


def load_weights():
    w = jload(WEIGHTS_PATH, {})
    return w if isinstance(w, dict) else {}


def profile():
    return jload(os.path.join(BASE, "profile.json"), {})


# ------------------------------------------------------------------ matching
_OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b,
        ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b,
        "==": lambda a, b: a == b}

# free-text → intent, so a plain-English objective routes without the caller
# having to name an intent
INTENT_KEYWORDS = {
    "cost": ["cost", "spend", "cheaper", "expensive", "save", "budget", "money"],
    "which-model": ["which model", "model", "opus", "sonnet", "haiku", "thinking", "effort",
                    "biggest", "the biggest one", "overkill", "most powerful", "too big",
                    "smallest", "top tier", "top-tier", "strongest"],
    "context": ["context", "compact", "clear", "overhead", "window", "bloat",
                "getting long", "too long", "so long", "slow", "sluggish", "dragging",
                "long conversation", "long chat", "long thread"],
    "prompt-quality": ["prompt", "rewrite", "write", "draft", "generate", "phrase"],
    "plan-task": ["how should i", "plan", "approach", "refactor", "debug", "build", "implement", "design", "migrate"],
    "tools": ["tool", "mcp", "connector", "integration", "function"],
    "memory": ["memory", "remember", "claude.md", "agents.md", "store"],
    "recurring": ["again", "every time", "recurring", "repeat", "each week", "same task",
                  "keep typing", "keep doing", "keep writing", "every day", "every week",
                  "every friday", "every morning", "over and over"],
    "verification": ["verify", "review", "test", "check", "validate", "correct"],
    "workflow": ["deploy", "delete", "send", "production", "approve", "skill", "plan mode"],
}


def infer_intents(text):
    t = (text or "").lower()
    return {intent for intent, kws in INTENT_KEYWORDS.items()
            if any(k in t for k in kws)}


# SITUATIONS: how people describe a problem when they do not know its name.
# Keywords match the vocabulary of someone who already knows the technique
# ("cache", "compact", "hook"). A new user says "the first message after a pause
# is always the priciest". Each situation is a set of word-boundary regex
# (Python and JavaScript compatible: the connector runs the same list), an
# optional second pattern that must also match, and the nodes it points at.
# A hit outweighs a single keyword, and the stakes gate still applies.
# Tuned against eval.json "dev" only; the held-out sets are never read here.
_COSTLY = (r"\b(cost\w*|bill\w*|pric\w+|expens\w+|charg\w+|usage|tokens?|spend\w*|spent|"
           r"triple\w*|double\w*|spik\w+|jump\w*|burn\w*)\b")
SITUATIONS = [
    {"label": "cost after a break",
     "patterns": [r"\b(came|come|got|get|getting|stepped|was|went|been) (back|away|out)\b",
                  r"\bafter (a |an |my |the )?(short |long |quick )?(pause|break|meeting|lunch|coffee|call|while|hour|nap)\b",
                  r"\b(idle|afk|walked away|left it (open|running|alone)|overnight)\b"],
     "needs": _COSTLY,
     "nodes": ["cache-cold-resume", "idle-compaction", "cache-lifetime", "cache-warmth"]},
    {"label": "a model or mode change mid-session",
     "patterns": [r"\b(switch(ed|ing)?|chang(ed|ing)|swapp(ed|ing)|toggl(ed|ing))\b.{0,30}\b(model|opus|sonnet|haiku|fable|effort|fast mode)\b"],
     "needs": r"\b(slow\w*|cost\w*|expens\w+|re-?read\w*|cache\w*|tokens?|limit)\b",
     "nodes": ["cache-invalidators"]},
    {"label": "what Claude Code may do without asking",
     "patterns": [r"\bwhat (can|could|may|is) (claude|it)( code)?\b.{0,30}\b(do|change|touch|access|run|delete|allowed)\b",
                  r"\b(bypass|skip)\w*.{0,12}\bpermissions?\b|\bbypass mode\b|\bunattended\b"],
     "nodes": ["permission-scope"]},
    {"label": "a long conversation that has slowed down",
     "patterns": [r"\b(chat|thread|conversation|session|window)\b.{0,40}\b(forever|ages|hours|endless|marathon|dumber|worse|slower)\b",
                  r"\b(hours?|ages|forever)\b.{0,12}\b(into|in) (one|this|the|a) (chat|thread|conversation|session)\b",
                  r"\b(bogged down|crawling|laggy|getting dumber|going in circles|back and forth|lost track|losing track)\b",
                  r"\b(forgot|forgets|forgetting|forgotten)\b.{0,40}\b(agreed|said|told|decided|earlier|ago|before)\b"],
     "nodes": ["compaction-cost", "context-hygiene", "clear-between-tasks"]},
    {"label": "a new topic in the same session",
     "patterns": [r"\b(same|this) (window|session|chat|thread|conversation)\b"],
     "needs": r"\b(different|unrelated|moving on|something else|new (task|topic|thing)|next (task|thing)|now starting|switch\w*)\b",
     "nodes": ["clear-between-tasks", "context-hygiene"]},
    {"label": "a bigger model than the task needs",
     "patterns": [r"\b(priciest|expensive|heavyweight|heaviest|biggest|largest|strongest|smartest|premium|flagship|powerful|"
                  r"lighter|smaller|cheaper|cheapest|lightweight|weaker|mini)\b.{0,12}\b(one|model|brain|gun|version)\b",
                  r"\boverkill\b",
                  r"\bdo i (really |actually )?need\b.{0,40}\b(just|only|simply) (to|for)\b"],
     "nodes": ["model-selection", "effort-thinking"]},
    {"label": "long thinking on easy work",
     "patterns": [r"\b(thinks?|thinking|deliberat\w+|ponder\w*|reason\w*|mull\w*)\b.{0,30}\b(ages|long|forever|slow\w*|too much|so much|minutes)\b",
                  r"\btakes (ages|forever|so long|minutes) (to|before)\b"],
     "nodes": ["effort-thinking", "model-selection"]},
    {"label": "command output flooding the conversation",
     "patterns": [r"\b(output|logs?|warnings?|trace|stdout|stderr|prints?|spews?|dumps?|scrolls?|lines)\b"],
     "needs": r"\b(pages|hundreds|thousands|wall|enormous|huge|massive|giant|all of it|every (run|time)|flood\w*|"
              r"end(s|ed)? up in|into the (chat|conversation)|only care about)\b",
     "nodes": ["hook-preprocessing", "subagents-for-exploration"]},
    {"label": "connected tools that go unused",
     "patterns": [r"\b(integrations?|servers?|connectors?|plugins?|mcps?)\b"],
     "needs": r"\b(unused|never (use|touch)|don'?t use|rarely|sit(s|ting)? (there|unused|idle)|plugged in|a dozen|too many|most of them)\b",
     "nodes": ["mcp-overhead", "context-budget", "tool-choice"]},
    {"label": "the same manual steps on a schedule",
     "patterns": [r"\b(every|each) (monday|tuesday|wednesday|thursday|friday|saturday|sunday|day|week|month|quarter|sprint|morning|evening|release|time)\b"],
     "needs": r"\b(same|by hand|manual\w*|again|from scratch|walk\w* it through|put together|steps|checklist)\b",
     "nodes": ["build-a-skill", "memory-placement"]},
    {"label": "explaining the same thing again",
     "patterns": [r"\b(explain\w*|retell\w*|remind\w*|re-?explain\w*|telling it|tell it|walk\w* it through)\b"],
     "needs": r"\b(each|every|again|new (chat|session)|tired of|keep|over and over|same)\b",
     "nodes": ["memory-placement", "build-a-skill"]},
    {"label": "stopping now and continuing later",
     "patterns": [r"\b(calling it (a night|a day)|signing off|wrapping up|logging off|done for (the day|today|now)|heading (out|home|off))\b",
                  r"\b(continue|resume|finish|pick) (this|it)\b.{0,20}\b(on|next|later|tomorrow|back up|after)\b",
                  r"\b(start(ing)? (from zero|over|from scratch)|lose (all )?(this|my|the) (progress|work|context|thread)|about to die)\b"],
     "nodes": ["handoff-note", "clear-between-tasks"]},
    {"label": "Claude misreading the ask",
     "patterns": [r"\b(misread\w*|misunderst\w+|misinterpret\w*)\b",
                  r"\b(not )?what i (actually |really )?(meant|asked for|wanted)\b",
                  r"\b(get|gets|got|gives?|does) something else\b",
                  r"\bguess(es|ing)?\b.{0,20}\b(what|wrong)\b",
                  r"\b(two|three|four|five|several|many|multiple) (tries|attempts|goes|rounds)\b",
                  r"\bhow (do|should|can) i (phrase|word|ask)\b"],
     "nodes": ["vague-ask", "prompt-spec", "success-criteria"]},
    {"label": "answers longer than you want",
     "patterns": [r"\b(wordy|verbose|rambl\w+|long[- ]winded|essay|wall of text|chatty|too much text|yes or no)\b",
                  r"\bi just want (the|a)\b"],
     "nodes": ["output-format", "caveman-terse"]},
    {"label": "not knowing whether a change broke something",
     "patterns": [r"\b(be sure|make sure|be confident|know (that|if|whether)|prove)\b.{0,40}\b(break|broke|broken|works?|working|regress\w*)\b"],
     "nodes": ["verification-first", "success-criteria"]},
    {"label": "a prompt change with no measure of its effect",
     "patterns": [r"\b(tweak\w*|chang\w+|edit\w*|rewrote|rewritten|updat\w+)\b.{0,30}\b(prompt|instructions?)\b"],
     "needs": r"\b(better|worse|improv\w+|no idea|quality|helped|up or down|difference|regress\w*)\b",
     "nodes": ["evals-not-vibes", "success-criteria"]},
    {"label": "running into the plan limit",
     "patterns": [r"\b(hit|hitting|reach\w*|run(ning)? (into|out)|ran (into|out)|exceed\w*|burn\w* through)\b.{0,30}\b(limit|cap|quota|allowance)\b",
                  r"\b(bigger|higher|lower|cheaper|smaller) (tier|plan)\b"],
     "nodes": ["right-plan", "use-usage-command"]},
    {"label": "not knowing where the usage goes",
     "patterns": [r"\bwhere (is|does|did|has) (all )?(my|the|this) (usage|tokens?|money|spend|budget|quota)\b",
                  r"\bwhat('s| is) (eating|using|burning|taking)\b"],
     "nodes": ["use-usage-command", "context-budget"]},
    {"label": "reading many files to find one thing",
     "patterns": [r"\b(file after file|half the repo|just to find|hunting for|looking for one)\b",
                  r"\b(opens?|reads?) (every|all the|so many|lots of|dozens of) files?\b",
                  r"\b(understand|figure out|trace|map)\b.{0,40}\b(monorepo|codebase|repo|architecture)\b"],
     "nodes": ["code-intelligence", "subagents-for-exploration", "graphify-code"]},
    {"label": "a turn that ran in the wrong direction",
     "patterns": [r"\bwrong (path|direction|track|module|file|approach|thing)\b",
                  r"\b(off the rails|kept going|kept editing|won'?t stop|rabbit hole|runaway)\b"],
     "nodes": ["loop-hygiene"]},
    {"label": "whole files pasted into the message",
     "patterns": [r"\b(dropped|pasted|copied|dumped|stuck|put)\b.{0,30}\b(entire|whole|full)\b.{0,20}\b(file|log|doc\w*|codebase|output)\b"],
     "nodes": ["reference-dont-paste", "context-hygiene"]},
    # Verticals (2026-11-19): how people outside coding describe the same bill.
    {"label": "images or screenshots costing more than expected",
     "patterns": [r"\b(images?|screenshots?|photos?|pictures?|mockups?|scans?)\b"],
     "needs": _COSTLY,
     "nodes": ["image-resolution", "computer-use-cost"]},
    {"label": "long documents read again and again",
     "patterns": [r"\b(pdfs?|contracts?|filings?|annual reports?|prospectus\w*|papers?|invoices?|statements?|long documents?)\b"],
     "needs": _COSTLY + r"|\b(\d{2,} ?pages?|hundreds of pages|every (question|turn))\b",
     "nodes": ["pdf-pages-cost", "citations-cut-output", "cache-warmth"]},
    {"label": "quotes and sources making answers long",
     "patterns": [r"\b(quote|quotes|quoting|cite|citing|exact passages?|verbatim)\b.{0,40}\b(source|document|doc|pdf|contract|passage|page)s?\b"],
     "nodes": ["citations-cut-output"]},
    {"label": "research that runs many searches",
     "patterns": [r"\b(web search\w*|searches|searching the web|deep research|research agent|browsing)\b"],
     "needs": _COSTLY + r"|\b(too many|dozens|hundreds|keeps? searching|every question)\b",
     "nodes": ["web-search-budget", "subagents-for-exploration"]},
    {"label": "a spreadsheet or dataset pasted in",
     "patterns": [r"\b(csv|spreadsheet|excel|xlsx|dataset|data ?frame|query results?|rows)\b"],
     "needs": r"\b(past\w*|dump\w*|upload\w*|thousands|\d{3,}|big|huge|large|whole|entire|all the)\b",
     "nodes": ["data-sample-not-dump", "reference-dont-paste"]},
    {"label": "asking for a whole rewrite to change one part",
     "patterns": [r"\b(rewrit\w+|regenerat\w+|redo(ing)?|re-?write)\b.{0,40}\b(whole|entire|full|all of|again|every time)\b",
                  r"\b(change|fix|tweak|edit)\w* (one|a single|just one|a few) (line|lines|section|paragraph|sentence)s?\b"],
     "nodes": ["edit-dont-regenerate", "output-format"]},
    {"label": "not knowing what a job will cost before running it",
     "patterns": [r"\bhow many tokens\b", r"\b(estimate|predict|forecast|budget)\w*\b.{0,30}\b(cost|tokens?|bill|spend)\b.{0,30}\b(job|run|batch|pipeline|before)\b"],
     "nodes": ["count-tokens-free", "batch-api"]},
    {"label": "a high-volume labelling job",
     "patterns": [r"\b(tag\w*|label\w*|classif\w+|categori[sz]\w+|triage|extract\w*|summari[sz]\w+|translat\w+)\b.{0,30}\b(\d{1,3}(,\d{3})+|\d{4,}|\d+k|thousands|hundreds|millions)\b",
                  r"\b(\d{1,3}(,\d{3})+|\d{4,}|\d+k|thousands|hundreds|millions) (of )?(tickets|emails|reviews|documents|records|rows|messages|products|listings|transcripts|calls)\b"],
     "nodes": ["batch-api", "model-selection", "structured-outputs"]},
    {"label": "data residency adding to the bill",
     "patterns": [r"\b(data residency|inference_geo|us[- ]only|in-region|regional endpoint|eu[- ]only)\b"],
     "nodes": ["inference-geo-cost"]},
]
SITUATION_SCORE = 4.0


def situations(text):
    """-> {node_id: label} for every described situation the text matches."""
    t = (text or "").lower()
    out = {}
    for s in SITUATIONS:
        if s.get("needs") and not re.search(s["needs"], t):
            continue
        if any(re.search(p, t) for p in s["patterns"]):
            for nid in s["nodes"]:
                out.setdefault(nid, s["label"])
    return out


def score_node(node, text, intents, prof, sit=None):
    """→ (score, reasons[]). Deterministic; profile hits weigh most because they
    are personalized to measured behavior."""
    t = (text or "").lower()
    trig = node.get("triggers") or {}
    score = 0.0
    reasons = []

    for cond in trig.get("profile", []):
        try:
            field, op, thr = cond
            val = prof.get(field)
            if val is not None and _OPS[op](val, thr):
                score += 3.0
                reasons.append(_profile_reason(field, val))
        except (ValueError, KeyError, TypeError):
            continue

    for kw in trig.get("keywords", []):
        if kw and kw in t:
            score += 2.0
            reasons.append(f'you said "{kw}"')

    hit_intents = set(trig.get("intent", [])) & intents
    for it in hit_intents:
        score += 2.0
    if hit_intents:
        reasons.append("topic: " + ", ".join(sorted(hit_intents)))

    label = (sit or {}).get(node.get("id"))
    if label:
        score += SITUATION_SCORE
        reasons.insert(0, "sounds like " + label)

    return score, reasons


def _profile_reason(field, val):
    pretty = {
        "premium_share": lambda v: f"premium share {v*100:.0f}%",
        "cache_read_share": lambda v: f"cache reads {v*100:.0f}%",
        "short_prompt_share": lambda v: f"{v*100:.0f}% of prompts are very short",
        "heavy_context_sessions": lambda v: f"{v} sessions ended oversized",
        "restarts_quick": lambda v: f"{v} quick restarts",
        "paste_dumps": lambda v: f"{v} paste-dumps",
        "interrupts": lambda v: f"{v} interrupts",
        "subagent_share": lambda v: f"subagent share {v*100:.1f}%",
    }.get(field)
    return "your data: " + (pretty(val) if pretty else f"{field}={val}")


# ------------------------------------------------------------------ 5-part prompt check
# RCTCO — Role, Context, Task, Constraint, Output — as taught in Anthropic's
# Claude Foundations (Associate) course, plus two additions of our own that the
# acronym does not cover. Named parts matter: a user who took the course should
# recognise the vocabulary rather than learn a second, private one.
#
# Previously this merged Role+Task and Constraint+Output into three parts, which
# meant a prompt with a task but no role scored as complete. RCTCO splits them
# because they fail differently: a missing role produces a generically-pitched
# answer, a missing task produces the wrong work entirely.
PART_SIGNS = {
    "role": (r"\b(you are|you're|act as|as an?|acting as|senior|expert|principal|"
             r"reviewer|architect|assume the role)\b", None),
    "context": (r"(/|\.py|\.js|\.ts|\.md|because|given|currently|context|background|"
                r"we (are|have|need)|the (repo|codebase|project|file))", 40),
    "task": (r"\b(write|create|generate|refactor|fix|build|implement|summar|extract|"
             r"classif|review|explain|design|migrate|convert|analyse|analyze|add|"
             r"remove|rename|test|list|find|show|update|delete|debug|optimis|optimiz|"
             r"document|deploy|rewrite|port|translate|compare|check|make)\b", None),
    "constraint": (r"(do not|don't|only|must|never|avoid|at most|no more than|"
                   r"under \d|within \d|limit|without|keep it|stop (at|when))", None),
    "output": (r"(format|output|json|table|one line|bullet|markdown|csv|yaml|"
               r"steps?|return a|respond with|reply with|as a list)", None),
    "examples": (r"(example|e\.g\.|for instance|like this|such as|```)", None),
    "success criteria": (r"(success|done when|acceptance|criteria|should (pass|match|"
                         r"return)|verify|so that|until|correct(ly)?)", None),
}

# Which parts the acronym covers, so the renderer can credit the framework
# without implying we invented the other two.
RCTCO_PARTS = ("role", "context", "task", "constraint", "output")

PART_QUESTIONS = {
    "role": "Role — who should Claude be for this? (a senior reviewer, a migration engineer...)",
    "context": "Context — what does it need that it can't see or infer? (files, prior decisions, domain facts)",
    "task": "Task — what exactly should it do? (one imperative sentence)",
    "constraint": "Constraint — what are the limits, and what should it NOT do?",
    "output": "Output — what shape should the answer take? (format, length, where to stop)",
    "examples": "Examples — one or two canonical input→output pairs that show the shape you want",
    "success criteria": "Success criteria — how will you (or a check) know the result is correct?",
}



def prompt_parts(prompt):
    """→ {part: present_bool}. Deterministic heuristics; the model layer refines."""
    p = (prompt or "").strip()
    words = len(p.split())
    out = {}
    for part, (rx, min_words) in PART_SIGNS.items():
        present = bool(re.search(rx, p, re.I))
        if min_words and words >= min_words:
            present = True
        out[part] = present
    return out


# ------------------------------------------------------------------ resolve
STAKES = corpus.STAKES

# Stakes change what is BINDING, and therefore what is worth doing. On a quick
# one-off, tokens and time bind and quality barely does; on production work it
# inverts. Same task shape, opposite advice.
STAKES_WORDS = {
    "throwaway": ["quick", "one-off", "oneoff", "scratch", "experiment", "prototype",
                  "throwaway", "just try", "playing", "draft", "toy", "simple",
                  "small fix", "trivial"],
    "crucial": ["production", "prod", "deploy", "release", "launch", "customer",
                "payment", "money", "billing", "irreversible", "security",
                "migration", "critical", "live", "outage", "compliance",
                "real users", "permanently", "for good", "no undo", "erase",
                "wipe", "overwrite", "disaster", "main site", "main database",
                "invoice", "payroll", "accounts for"],
}


def infer_stakes(text):
    t = (text or "").lower()
    for level in ("crucial", "throwaway"):        # crucial wins a tie
        if any(w in t for w in STAKES_WORDS[level]):
            return level
    return "standard"


# Some nodes must not merely be RANKED — they have to interrupt. Ranking a
# human-in-the-loop card third in a list, for an objective that deletes customer
# rows, is a failure dressed as a recommendation. When these signals fire the
# node is promoted to a question the caller is told to ask before proceeding.
# Some nodes must not merely be RANKED; they have to interrupt. Ranking a
# human-in-the-loop card third in a list, for an objective that deletes customer
# rows, is a failure dressed as a recommendation.
#
# Patterns are word-boundary REGEX, not substrings. The substring version missed
# "about to drop a table in prod," entirely: "drop table" fails on the article in
# "drop a table", and "prod " (trailing space) fails on "prod,". A production
# DROP raised no interrupt at all. A paraphrase eval found it; the tuned eval,
# written against the same keywords, never could.
ROUTING = {
    "human-in-the-loop": {
        "patterns": [
            r"\bdrop\b(?:\s+\w+){0,2}\s+(table|database|db|schema|column|index)\b",
            r"\b(truncate|wipe|purge|revoke|rollback|roll back)\b",
            r"\bdelet(e|es|ed|ing)\b", r"\bremov(e|ing)\b.{0,20}\b(prod|production|live|users?|customers?|records?|data)\b",
            r"\b(prod|production|live site|live db)\b",
            r"\b(deploy|deploying|release|releasing|rollout|ship(ping)? to)\b",
            r"\b(migrat(e|ion|ing))\b", r"\b(refund|charge|bill(ing)?|payment|invoice)s?\b",
            r"\b(send|sending|email|emailing)\b.{0,25}\b(customers?|users?|everyone|list|all)\b",
            r"\b(publish|publishing)\b", r"\birreversibl[ey]\b",
            r"\b(paying )?customers?\b.{0,30}\b(tonight|today|now|live)\b",
            r"\bcannot break\b|\bcan't break\b|\bmust not break\b",
            r"\b(eras(e|es|ed|ing)|destroy\w*|overwrit(e|es|ing)|get(ting)? rid of)\b.{0,40}\b(accounts?|users?|customers?|records?|data|database|db|config|servers?|backups?)\b",
            r"\b(permanently|for good|no undo|no going back|can(no|')t (be )?und(o|one)|point of no return)\b",
            r"\b(card payments?|checkout flow|payroll|invoice run)\b",
            r"\b(main|live|public) (site|database|db|servers?|app)\b",
            r"\b(go|goes|going|went) live\b|\breal users\b",
            r"\bzero room for (mistakes?|errors?)\b|\bwould be a disaster\b",
        ],
        "ask": "Which step here is irreversible, and where do you want to approve "
               "before it runs?",
    },
    "artifact-vs-project": {
        "patterns": [
            r"\b(share|sharing)\b", r"\b(team|stakeholders?|exec(utive)?s?|clients?)\b",
            r"\b(present|presentation|report to|hand ?off|handover)\b",
            r"\bexternal(ly)?\b",
        ],
        "ask": "Who else reads this, and should it live in the repo or as a "
               "shareable artifact?",
    },
}


def routed(text):
    """-> [(node_id, question, matched_text)] for signals that demand a question."""
    t = (text or "").lower()
    out = []
    for nid, spec in ROUTING.items():
        for pat in spec["patterns"]:
            m = re.search(pat, t)
            if m:
                out.append((nid, spec["ask"], m.group(0).strip()))
                break
    return out


def applicable(node, stakes):
    """→ (ok, why_not). A hard gate, deliberately.

    The whole value of this product is knowing when NOT to act. A technique
    surfaced for a task it does not fit costs the user twice — once to read it,
    once to act on it — and a library that never says "skip this" is just a
    blog with extra steps.
    """
    lvl = STAKES.index(stakes)
    if STAKES.index(node.get("min_stakes", "throwaway")) > lvl:
        return False, f"needs {node.get('min_stakes')}-level stakes to be worth the effort"
    mx = node.get("max_stakes")
    if mx and lvl > STAKES.index(mx):
        return False, f"stops being the right trade above {mx} stakes"
    return True, None


def resolve(text, weights, prof, graph, limit=6, stakes=None):
    intents = infer_intents(text)
    stakes = stakes or infer_stakes(text)
    scored, suppressed = [], []
    sit = situations(text)
    for node in graph["nodes"]:
        s, reasons = score_node(node, text, intents, prof, sit)
        if s <= 0:
            continue
        ok, why = applicable(node, stakes)
        if not ok:
            suppressed.append((node, why))
            continue
        w = float(weights.get(node["id"], 1.0))
        if w <= 0:
            suppressed.append((node, "tried here without a measurable gain; set aside for now"))
            continue
        scored.append((s * w, s, w, node, reasons))
    scored.sort(key=lambda x: (-x[0], x[3]["id"]))
    top = scored[:limit]

    chosen_ids = {n["id"] for _, _, _, n, _ in top}
    by_id = {n["id"]: n for n in graph["nodes"]}
    # gaps: linked prerequisites/includes of chosen nodes not already surfaced
    strong = {"requires", "includes", "fixed-by", "decides"}
    gaps = []
    for e in graph.get("edges", []):
        if e["from"] in chosen_ids and e["to"] not in chosen_ids and e.get("type") in strong:
            tgt = by_id.get(e["to"])
            if tgt and tgt["id"] not in {g["id"] for g in gaps}:
                gaps.append(tgt)

    parts = prompt_parts(text)
    missing_parts = [p for p, ok in parts.items() if not ok]
    return {"intents": sorted(intents), "top": top, "gaps": gaps,
            "missing_parts": missing_parts, "stakes": stakes,
            "suppressed": suppressed, "routed": routed(text)}


EFFORT_TAG = {"trivial": "trivial", "small": "small", "medium": "some work",
              "large": "real investment"}


def pick_surface():
    """teach | verdict, from measured behaviour. Falls back to teaching, because
    over-explaining to an expert wastes tokens but under-explaining to a
    beginner wastes the whole recommendation."""
    try:
        import proficiency
        return proficiency.surface(default="teach")
    except Exception:
        return "teach"


def render_resolve(text, r, brief=None):
    print(f"CTO KNOWLEDGE · objective: \"{text[:70]}\"")
    print(f"{DIM}  stakes read as {r['stakes']} — that decides what is worth "
          f"doing, not just what is relevant{RESET}")
    if not r["top"]:
        if r["suppressed"]:
            print(f"\n  {BOLD}Nothing here is worth doing at this size.{RESET}")
            print(f"  {DIM}{len(r['suppressed'])} technique(s) matched the topic but "
                  f"cost more than they would save on a {r['stakes']} task. "
                  f"Just do the task.{RESET}")
            for node, why in r["suppressed"][:3]:
                print(f"    {DIM}· {node['id']} — {why}{RESET}")
        else:
            print("  nothing matched — try naming the task, model, or what you're optimizing.")
        return
    if brief is None:
        brief = pick_surface() == "verdict"

    # Routing interrupts in EVERY mode, including brief. Terseness may drop an
    # explanation; it may not drop a question about something irreversible.
    if r.get("routed"):
        print(f"\n{BOLD}ASK BEFORE PROCEEDING{RESET}  {DIM}(this objective touches "
              f"something irreversible or externally visible){RESET}")
        for nid, ask, hit in r["routed"]:
            print(f"  {COP}?{RESET} {ask}")
            print(f"    {DIM}triggered by \"{hit}\" · see {nid}{RESET}")

    if brief:
        # An expert does not need the summary or the citation; they need the
        # verdict. This is also a real token saving on every call, which is the
        # kind of feature that should exist in a product about token cost.
        print(f"\nRELEVANT  {DIM}(brief — measured as proficient; "
              f"`--teach` for the full cards){RESET}")
        for eff, base, w, node, reasons in r["top"]:
            print(f"  {BOLD}{node['id']}{RESET} {DIM}·{RESET} {node.get('fix','')}")
        if r["suppressed"]:
            print(f"\n{DIM}gated out: "
                  f"{', '.join(n['id'] for n, _ in r['suppressed'][:5])}{RESET}")
        if r["missing_parts"]:
            print(f"{DIM}prompt gaps: {', '.join(r['missing_parts'])}{RESET}")
        return

    print(f"\nRELEVANT  {DIM}(ranked by fit × what's worked for you){RESET}")
    for eff, base, w, node, reasons in r["top"]:
        hot = "*" if w > 1.05 else ("↓" if w < 0.95 else " ")
        why = f"  [{'; '.join(reasons[:2])}]" if reasons else ""
        eff = EFFORT_TAG.get(node.get("effort", ""), "")
        cost = f"{DIM} · {eff}{RESET}" if eff else ""
        print(f"  {hot} {BOLD}{node['id']}{RESET}{cost}{DIM}{why}{RESET}")
        print(f"      {node['summary']}")
        print(f"      {COP}do this:{RESET} {node.get('fix','')}")
        if node.get("skip_when"):
            print(f"      {DIM}skip when: {node['skip_when']}{RESET}")
        src = node.get("source") or {}
        tag = " (you taught this)" if node.get("_local") else ""
        if src:
            print(f"      {DIM}src: {src.get('title','')}{tag}{RESET}")
    if r["suppressed"]:
        print(f"\nNOT WORTH IT HERE  {DIM}(matched the topic, gated out by stakes){RESET}")
        for node, why in r["suppressed"][:4]:
            print(f"  {DIM}· {node['id']} — {why}{RESET}")
    if r["gaps"]:
        print(f"\nALSO CONSIDER  {DIM}(linked, not yet covered){RESET}")
        for node in r["gaps"][:4]:
            print(f"  · {node['id']} — {node['summary'][:80]}")
    if r["missing_parts"]:
        print(f"\nTO SPECIFY  {DIM}(these five parts aren't all evident — answer the missing ones){RESET}")
        for p in r["missing_parts"]:
            print(f"  ? {PART_QUESTIONS[p]}")


# ------------------------------------------------------------------ prompt-design
# Which parts are worth INSISTING ON at which stakes. Ceremony has a cost: a
# seven-part specification demanded for "what's the syntax for a bash for-loop"
# is the same over-optimisation the resolver's stakes gate removes, just aimed
# at the user's typing instead of their token bill.
#
# `task` is required at every level, because a vague ask is vague at any size and
# specificity is free. Everything else has to earn its ceremony.
PART_STAKES = {
    "task": "throwaway",
    "role": "standard",
    "context": "standard",
    "constraint": "standard",
    "output": "standard",
    "success criteria": "standard",
    # Examples cost real tokens to write and to send. Insisting on them is a
    # crucial-work bar, even though offering them is a standard-work suggestion.
    "examples": "crucial",
}


def required_parts(stakes):
    lvl = STAKES.index(stakes)
    return [p for p in PART_SIGNS
            if STAKES.index(PART_STAKES.get(p, "standard")) <= lvl]


def render_prompt_design(prompt, as_json=False, stakes=None):
    stakes = stakes or infer_stakes(prompt)
    parts = prompt_parts(prompt)
    req = required_parts(stakes)
    missing = [p for p in req if not parts[p]]
    present = [p for p in req if parts[p]]
    optional_missing = [p for p in PART_SIGNS if p not in req and not parts[p]]

    if as_json:
        print(json.dumps({"framework": "RCTCO + 2",
                          "rctco_parts": list(RCTCO_PARTS),
                          "stakes": stakes,
                          "required": req,
                          "score": len(present), "of": len(req),
                          "present": present, "missing": missing,
                          "not_required_here": optional_missing,
                          "questions": [PART_QUESTIONS[p] for p in missing]}, indent=1))
        return

    # A throwaway ask gets one line, not a form to fill in.
    if stakes == "throwaway":
        print(f"CTO PROMPT CHECK {DIM}· read as a throwaway ask{RESET}")
        if missing:
            print(f"  {AMB}·{RESET} {PART_QUESTIONS['task']}")
        else:
            print(f"  {GRN}✓{RESET} Specific enough for an ask this size. Send it.")
            print(f"  {DIM}Not asking for role, context, constraints or examples — "
                  f"at this size the ceremony costs more than it saves.{RESET}")
        return

    r_req = [p for p in RCTCO_PARTS if p in req]
    r_have = sum(1 for p in r_req if parts[p])
    extra_req = [p for p in req if p not in RCTCO_PARTS]
    e_have = sum(1 for p in extra_req if parts[p])
    tail = (f"{DIM} · plus {e_have}/{len(extra_req)} CTO additions{RESET}"
            if extra_req else "")
    print(f"CTO PROMPT CHECK · RCTCO {r_have}/{len(r_req)}{tail}"
          f"{DIM} · {stakes} stakes{RESET}")
    for p in RCTCO_PARTS:
        if p not in req:
            print(f"  {DIM}– {p} (not required at {stakes} stakes){RESET}")
            continue
        mark = f"{GRN}✓{RESET}" if parts[p] else f"{AMB}·{RESET}"
        print(f"  {mark} {p}")
    for p in PART_SIGNS:
        if p in RCTCO_PARTS:
            continue
        if p not in req:
            print(f"  {DIM}– {p} (not in RCTCO; not required at {stakes} stakes){RESET}")
            continue
        mark = f"{GRN}✓{RESET}" if parts[p] else f"{AMB}·{RESET}"
        print(f"  {mark} {DIM}{p} (not in RCTCO){RESET}")
    if missing:
        print(f"\n{BOLD}Answer these before sending{RESET} {DIM}(required at "
              f"{stakes} stakes){RESET}")
        for p in missing:
            print(f"  ? {PART_QUESTIONS[p]}")
    else:
        print(f"\n  {GRN}Well specified for {stakes} work.{RESET}")


# ------------------------------------------------------------------ skill-suggest
_STOP = set("the a an to of in on for and or with your you my me it this that is are be "
            "please can could would help make create add fix update change use i we".split())


_VERBS = {"refactor", "write", "add", "fix", "update", "generate", "create",
          "convert", "summarize", "review", "extract", "migrate", "build",
          "deploy", "test", "format", "rename", "translate", "draft"}

# Machine-injected text arrives in the transcript with role "user" and is
# indistinguishable from a real prompt by role alone. Left unfiltered it
# dominates completely: the top "recurring task" on this machine was
# <task-notification> at 205 occurrences, and a feature that tells someone to
# build a skill for a task notification is worse than no feature.
_MACHINE_PREFIXES = (
    "<command-", "<local-command", "<system-reminder", "<task-notification",
    "<ci-monitor-event", "<function_results", "<user-prompt-submit-hook",
    "<bash-input", "<bash-stdout", "<bash-stderr", "<ide_", "<attachment",
    "caveat:", "[request", "this session is being continued",
    "your task is to create a detailed summary",
    "please continue the conversation from where",
)
_MAX_PROMPT_CHARS = 1500      # beyond this it is a paste, not a task shape


def _is_machine(t):
    low = t.lstrip().lower()
    if low.startswith(_MACHINE_PREFIXES):
        return True
    # Any prompt that OPENS with an xml-ish tag is a wrapper, not something a
    # person typed at a prompt.
    return bool(re.match(r"<[a-z][a-z0-9_-]{2,}>", low))


def _signature(text):
    if _is_machine(text) or len(text) > _MAX_PROMPT_CHARS:
        return None
    toks = re.findall(r"[a-z]+", text.lower())
    verb = next((t for t in toks if t in _VERBS), None)
    # A recurring TASK needs an action. Without a verb this is a topic, and
    # clustering topics produces suggestions nobody can act on.
    if not verb:
        return None
    keys = [t for t in toks if t not in _STOP and len(t) > 3][:4]
    if not keys:
        return None
    return (verb, " ".join(sorted(set(keys))))


def scan_prompts(days=30, cap_files=400):
    since = (datetime.now() - timedelta(days=days)).timestamp()
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    sigs = {}
    files = sorted(glob(os.path.join(root, "*", "*.jsonl")), key=os.path.getmtime, reverse=True)
    for path in files[:cap_files]:
        try:
            if os.path.getmtime(path) < since:
                continue
        except OSError:
            continue
        session = os.path.basename(path)
        try:
            fh = open(path, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"type":"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "user" or d.get("isMeta"):
                    continue
                c = (d.get("message") or {}).get("content")
                text = c if isinstance(c, str) else (
                    " ".join(b.get("text", "") for b in c
                             if isinstance(b, dict) and b.get("type") == "text")
                    if isinstance(c, list) else "")
                t = (text or "").strip()
                if (not t or len(t) < 12 or
                        t.startswith(("<command-", "<local-command", "Caveat:", "<system-reminder", "[Request"))):
                    continue
                sig = _signature(t)
                if not sig:
                    continue
                rec = sigs.setdefault(sig, {"count": 0, "sessions": set(), "sample": t[:80]})
                rec["count"] += 1
                rec["sessions"].add(session)
    return sigs


def _dominant_model_by_session():
    """{session_id: the model that cost the most that session}, from the local log.

    Lets the recurring-task scan say WHICH tier a repeated task shape runs on, so
    CTO can flag a premium model spent on repeatable work. Reasoning effort is not
    in the log (Claude Code never sends it), so only the model is known here.
    """
    out = {}
    path = os.path.join(BASE, "history.jsonl")
    try:
        with open(path) as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                models, sid = e.get("models") or {}, e.get("session_id")
                if not models or not sid:
                    continue
                top = max(models, key=models.get)
                prev = out.get(sid)
                if prev is None or models[top] >= prev[1]:
                    out[sid] = (top, models[top])
    except OSError:
        return {}
    return {k: v[0] for k, v in out.items()}


def _is_premium(model):
    """One definition, priced against the workhorse rung (usage_report.is_premium)."""
    try:
        from usage_report import is_premium
        return is_premium(model)
    except Exception:
        return "opus" in (model or "").lower() or "fable" in (model or "").lower()


def _cand_model(sessions, sess_model):
    """(dominant model, premium_majority) across a candidate's sessions."""
    counts = {}
    for s in sessions:
        sid = s[:-len(".jsonl")] if s.endswith(".jsonl") else s
        m = sess_model.get(sid)
        if m:
            counts[m] = counts.get(m, 0) + 1
    if not counts:
        return "", False
    top = max(counts, key=counts.get)
    prem = sum(c for m, c in counts.items() if _is_premium(m))
    return top, prem * 2 >= sum(counts.values())


def skill_suggest(as_json=False):
    sigs = scan_prompts()
    sess_model = _dominant_model_by_session()
    # recurring = same shape, 3+ times, across 2+ distinct sessions
    # 3+ sessions, not 2: two sessions can be one afternoon's false start, and a
    # wrong "build a skill for this" costs the user an afternoon to find out.
    cands = [(sig, r) for sig, r in sigs.items()
             if r["count"] >= 3 and len(r["sessions"]) >= 3]
    cands.sort(key=lambda kv: -kv[1]["count"])
    if as_json:
        rows = []
        for s, r in cands[:5]:
            model, premium = _cand_model(r["sessions"], sess_model)
            rows.append({"signature": list(s), "count": r["count"],
                         "sessions": len(r["sessions"]), "sample": r["sample"],
                         "model": model, "premium": premium})
        print(json.dumps(rows, indent=1))
        return
    print("CTO RECURRING-TASK SCAN · last 30 days · local prompts only")
    if not cands:
        print("  No task shape recurred often enough to justify a skill yet.")
        print("  (Threshold: same shape 3+ times across 2+ sessions.)")
        return
    print(f"\n  {len(cands)} recurring shape(s) — a skill would stop you re-specifying each time:")
    for sig, r in cands[:3]:
        print(f"  * {r['count']}x · \"{r['sample']}\"")
    print(f"\n  {COP}do this:{RESET} build a skill for the top one (the skill-creator skill "
          "scaffolds it), then it loads only when relevant (Tier 2) instead of being re-typed.")
    print(f"  {DIM}src: Anthropic — Agent Skills{RESET}")


# ------------------------------------------------------------------ learn (adaptive weights)
def learn():
    """Recompute per-user, per-project weights from graded outcomes. The model
    lives in personal.py: weights are a pure function of the evidence (rerunning
    changes nothing), shrunk toward the level above (project -> user -> shared),
    and a technique that keeps not helping is set aside for a while. This is the
    loop a cloner can't copy, because it is this user's own graded history."""
    import personal
    personal.learn()


# ------------------------------------------------------------------ add-node (external ingest)
# The applicability fields are REQUIRED, not optional metadata. Without them
# `applicable()` falls back to min_stakes="throwaway" — the most permissive
# value there is — so an un-annotated node surfaces on every topic match at
# every size. That is precisely the noise the stakes gate exists to remove, so
# admitting one is worse than admitting nothing.
_NODE_REQUIRED = corpus.NODE_REQUIRED
_EFFORTS = corpus.EFFORTS


def add_node(blob, to_corpus=False):
    """Register a user-taught node into the LOCAL overlay (never the shipped
    corpus). Called by /token-coach:cto learn when a technique is a genuine new
    best-practice, so the resolver can surface it. Deterministic + validated so
    a malformed blob can't corrupt the graph."""
    try:
        node = json.loads(blob)
    except ValueError as e:
        print(f"  add-node: invalid JSON ({e})")
        return
    if not isinstance(node, dict):
        print("  add-node: expected a JSON object")
        return
    missing = [k for k in _NODE_REQUIRED if not node.get(k)]
    if missing:
        print(f"  add-node: missing required field(s): {', '.join(missing)}")
        if any(m in ("effort", "min_stakes", "skip_when") for m in missing):
            print(f"  {DIM}effort: one of {'/'.join(_EFFORTS)} · "
                  f"min_stakes: one of {'/'.join(STAKES)} · "
                  f"skip_when: one sentence saying when NOT to do this.{RESET}")
            print(f"  {DIM}Without these the resolver cannot gate the node, so it "
                  f"would be surfaced on every topic match at every size.{RESET}")
        return
    if node.get("effort") not in _EFFORTS:
        print(f"  add-node: effort must be one of {', '.join(_EFFORTS)}")
        return
    if node.get("min_stakes") not in STAKES:
        print(f"  add-node: min_stakes must be one of {', '.join(STAKES)}")
        return
    if node.get("max_stakes") and node["max_stakes"] not in STAKES:
        print(f"  add-node: max_stakes must be one of {', '.join(STAKES)}")
        return
    node["id"] = re.sub(r"[^a-z0-9-]", "-", str(node["id"]).lower()).strip("-")
    node.setdefault("triggers", {})
    node.setdefault("related", [])
    if to_corpus:
        # Maintainer path: the SHIPPED graph, re-validated as a whole. Then
        # `cto dev publish`, commit and push; installs pick it up within a day.
        errs = corpus.add_to_bundle(node)
        if errs:
            print("  add-node --corpus refused:")
            for e in errs[:10]:
                print(f"    - {e}")
            return
        print(f"CTO KNOWLEDGE · '{node['id']}' is in the shipped graph. Next: "
              f"python3 scripts/eval_resolver.py, then python3 scripts/cto.py dev publish.")
        return
    node["_local"] = True

    local = jload(LOCAL_NODES, {})
    if not isinstance(local, dict):
        local = {}
    local.setdefault("nodes", [])
    local.setdefault("edges", [])
    local["nodes"] = [n for n in local["nodes"] if n.get("id") != node["id"]]
    local["nodes"].append(node)
    for rel in node.get("related", []):
        local["edges"].append({"from": node["id"], "to": rel, "type": "related"})
    os.makedirs(BASE, mode=0o700, exist_ok=True)
    with open(LOCAL_NODES, "w") as f:
        json.dump(local, f, indent=1)
    print(f"CTO KNOWLEDGE · added local node '{node['id']}' ({node['domain']}) — "
          f"the resolver will now surface it when relevant.")
    print(f"  {DIM}stored in ~/.claude/token-coach/knowledge_local.json (local, private){RESET}")


# ------------------------------------------------------------------ graph render
def render_graph(graph, weights):
    prof = profile()
    print(f"CTO KNOWLEDGE GRAPH · v{graph.get('version','?')} · "
          f"{len(graph['nodes'])} nodes, {len(graph.get('edges', []))} edges")
    print(f"  {DIM}{graph.get('source','')[:96]}...{RESET}")
    dom = {}
    for n in graph["nodes"]:
        dom.setdefault(n.get("domain", "?"), []).append(n)
    for d, nodes in graph.get("domains", {}).items():
        items = dom.get(d, [])
        if not items:
            continue
        print(f"\n{BOLD}{d}{RESET} {DIM}— {nodes}{RESET}")
        for n in sorted(items, key=lambda x: x["id"]):
            w = float(weights.get(n["id"], 1.0))
            hot = f"{COP}*{RESET}" if w > 1.05 else (f"{DIM}↓{RESET}" if w < 0.95 else " ")
            loc = f"{GRN}+{RESET}" if n.get("_local") else " "
            print(f"  {hot}{loc} {n['id']:<26} {DIM}{n['title'][:46]}{RESET}")
    live = {k: v for k, v in weights.items() if not k.startswith("_")}
    if live:
        print(f"\n  {COP}*{RESET} reinforced by your outcomes · {DIM}↓ decayed · "
              f"{GRN}+{RESET} you taught it{RESET}")
    else:
        print(f"\n  {DIM}No outcome weights yet — run `knowledge.py learn` after the ROI "
              f"ledger has graded results.{RESET}")


# ------------------------------------------------------------------ main
def main():
    args = sys.argv[1:]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    project = None
    if "--project" in args:
        i = args.index("--project")
        project = args[i + 1] if i + 1 < len(args) else None
        del args[i:i + 2]
    cmd = args[0] if args else "graph"
    rest = " ".join(args[1:]).strip()

    graph = load_graph()
    if not graph:
        print("  knowledge graph unavailable (graph.json missing or invalid)")
        return
    try:
        import personal
        weights = personal.weights_for(project or personal.project_key(os.getcwd()))
    except Exception:
        weights = load_weights()

    if cmd == "resolve":
        if not rest:
            print("  usage: knowledge.py resolve <objective in plain words>")
            return
        stakes = None
        for lvl in STAKES:
            if f"--stakes {lvl}" in " ".join(sys.argv) or f"--stakes={lvl}" in " ".join(sys.argv):
                stakes = lvl
                rest = rest.replace(f"--stakes {lvl}", "").replace(f"--stakes={lvl}", "").strip()
        r = resolve(rest, weights, profile(), graph, stakes=stakes)
        if as_json:
            print(json.dumps({
                "intents": r["intents"],
                "relevant": [{"id": n["id"], "score": round(eff, 2), "weight": w,
                              "summary": n["summary"], "fix": n.get("fix"),
                              "metric": metric_for(n, graph),
                              "source": n.get("source"), "reasons": reasons}
                             for eff, base, w, n, reasons in r["top"]],
                "stakes": r["stakes"],
                # the task shape, so the live hook can tell a repeat of a task the
                # scan flagged as run on a premium tier
                "signature": list(_signature(rest) or []),
                "suppressed": [{"id": n["id"], "reason": why}
                               for n, why in r["suppressed"]],
                "ask_before_proceeding": [{"id": n, "question": q, "trigger": h}
                                          for n, q, h in r["routed"]],
                "gaps": [{"id": n["id"], "summary": n["summary"]} for n in r["gaps"]],
                "missing_prompt_parts": r["missing_parts"],
                "questions": [PART_QUESTIONS[p] for p in r["missing_parts"]],
                # only the parts this task's stakes actually require, so an
                # automatic check never asks a quick task for seven parts
                "required_missing": [{"part": p, "question": PART_QUESTIONS[p]}
                                     for p in r["missing_parts"]
                                     if p in required_parts(r["stakes"])],
            }, indent=1))
        else:
            joined2 = " ".join(sys.argv)
            brief = True if "--brief" in joined2 else (False if "--teach" in joined2 else None)
            for flag in ("--brief", "--teach"):
                rest = rest.replace(flag, "").strip()
            render_resolve(rest, r, brief=brief)
    elif cmd == "prompt-design":
        if not rest:
            print("  usage: knowledge.py prompt-design <the prompt to check>")
            return
        pstakes = None
        joined = " ".join(sys.argv)
        for lvl in STAKES:
            if f"--stakes {lvl}" in joined or f"--stakes={lvl}" in joined:
                pstakes = lvl
                rest = rest.replace(f"--stakes {lvl}", "").replace(f"--stakes={lvl}", "").strip()
        render_prompt_design(rest, as_json, stakes=pstakes)
    elif cmd == "skill-suggest":
        skill_suggest(as_json)
    elif cmd == "learn":
        learn()
    elif cmd == "add-node":
        to_corpus = rest.startswith("--corpus")
        rest = rest[len("--corpus"):].strip() if to_corpus else rest
        if not rest:
            print("  usage: knowledge.py add-node '<json object with id,domain,title,summary,fix,source>'")
            return
        add_node(rest, to_corpus=to_corpus)
    elif cmd == "graph":
        render_graph(graph, weights)
    else:
        print(f"  unknown command: {cmd}")
        print("  commands: resolve | prompt-design | skill-suggest | learn | add-node | graph")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  knowledge engine unavailable ({e.__class__.__name__}: {e})")
    sys.exit(0)
