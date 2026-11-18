#!/usr/bin/env python3
"""CTO: what kind of work you do with Claude, and the techniques that pay for it.

Generalise, then personalise. The library holds techniques for every way people
use Claude: code, documents, data, writing, research, images and repeated jobs.
This view reads your own prompts on this machine, estimates how your work splits
across those kinds, and shows the few techniques that matter most for the kinds
you actually do. Someone who reviews contracts gets PDF and citation advice;
someone tagging tickets gets the job planner; a coder gets neither.

Nothing leaves the machine. Only counts are kept; no prompt text is stored.

  verticals.py [days] [--all] [--json]
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# Each kind of work: words that mark a prompt as that kind, and the techniques
# in the library (graph.json ids) that pay most for it, best first. A prompt can
# count toward more than one kind. `job` names a job_plan preset when the kind
# is a repeated job.
VERTICALS = [
    {"id": "code", "name": "Code",
     "words": r"\b(code|bug|fix|function|refactor|test|tests|deploy|repo|commit|merge|branch|"
              r"compile|stack ?trace|exception|endpoint|api|component|typescript|python|javascript|"
              r"sql migration|lint|build|script|hook|plugin)\b",
     "nodes": ["plan-mode", "subagents-for-exploration", "code-intelligence", "verification-first",
               "clear-between-tasks"]},
    {"id": "documents", "name": "Documents (legal, finance, policy, research papers)",
     "words": r"\b(pdfs?|contracts?|clauses?|agreements?|filings?|annual reports?|prospectus|drhp|"
              r"invoices?|statements?|policy documents?|terms|papers?|10-k|due diligence)\b",
     "nodes": ["pdf-pages-cost", "citations-cut-output", "cache-warmth", "reference-dont-paste"]},
    {"id": "data", "name": "Data and analysis",
     "words": r"\b(csv|spreadsheet|excel|xlsx|dataset|dataframe|pandas|sql|query|queries|dashboard|"
              r"metrics?|analytics|chart|pivot|cohort|funnel|rows|columns)\b",
     "nodes": ["data-sample-not-dump", "reference-dont-paste", "hook-preprocessing", "structured-outputs"]},
    {"id": "writing", "name": "Writing and content",
     "words": r"\b(blog|post|article|newsletter|caption|copy|copywriting|headline|tweet|thread|"
              r"linkedin|instagram|email draft|draft|rewrite|tone|seo|landing page|script|story)\b",
     "nodes": ["edit-dont-regenerate", "output-format", "examples-fewshot", "prompt-spec"]},
    {"id": "research", "name": "Research and the web",
     "words": r"\b(research|sources?|look up|search(es|ing)?|compare|competitors?|market|"
              r"find out|browse|web fetch|citations?|literature)\b",
     "nodes": ["web-search-budget", "subagents-for-exploration", "citations-cut-output", "context-budget"]},
    {"id": "images", "name": "Images, design and screen automation",
     "words": r"\b(images?|screenshots?|photos?|pictures?|design|figma|mockups?|logo|thumbnail|"
              r"video|reel|frames?|computer use|browser automation|click)\b",
     "nodes": ["image-resolution", "computer-use-cost", "cache-warmth"]},
    {"id": "jobs", "name": "Repeated jobs (classify, extract, tag, grade)",
     "words": r"\b(classif\w+|label\w*|tag(s|ging)?|extract\w*|categori[sz]\w+|batch|bulk|pipeline|"
              r"every row|each row|for each|backfill|cron|schedul\w+|automat\w+|grade|grading)\b",
     "nodes": ["batch-api", "count-tokens-free", "model-selection", "structured-outputs", "build-a-skill"],
     "job": "classify"},
]
MIN_SHARE = 0.10     # a kind under a tenth of your prompts is not "your work"
MIN_PROMPTS = 20     # below this the split is noise; say so instead
TOP = 3
SHOW_KINDS, SHOW_TIPS = 3, 2   # what the plain view prints; --all prints everything


def classify(text):
    t = (text or "").lower()
    return [v["id"] for v in VERTICALS if re.search(v["words"], t)]


def split(texts):
    """-> (counts per kind, prompts that matched any kind, total prompts)."""
    counts = {v["id"]: 0 for v in VERTICALS}
    matched = 0
    for t in texts:
        kinds = classify(t)
        if kinds:
            matched += 1
        for k in kinds:
            counts[k] += 1
    return counts, matched, len(texts)


def recommend(counts, matched, graph=None):
    """Kinds that make up at least MIN_SHARE of matched prompts, each with its
    top techniques looked up in the library. Deterministic."""
    if graph is None:
        import knowledge as K
        graph = K.load_graph() or {"nodes": []}
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    out = []
    for v in VERTICALS:
        share = counts.get(v["id"], 0) / matched if matched else 0.0
        if share < MIN_SHARE:
            continue
        tips = [{"id": nid, "title": nodes[nid]["title"], "fix": nodes[nid]["fix"]}
                for nid in v["nodes"] if nid in nodes][:TOP]
        item = {"id": v["id"], "name": v["name"], "share": round(share, 3), "techniques": tips}
        if v.get("job"):
            item["job_preset"] = v["job"]
        out.append(item)
    out.sort(key=lambda x: -x["share"])
    return out


def build(days=30):
    import usage_profile as P
    since = (datetime.now() - timedelta(days=days)).timestamp()
    texts, _, _ = P.scan_user_side(since, keep_text=True)
    counts, matched, total = split(texts)
    return {"days": days, "prompts": total, "matched": matched, "counts": counts,
            "kinds": recommend(counts, matched) if total >= MIN_PROMPTS else [],
            "enough": total >= MIN_PROMPTS}


def render(r, everything=False):
    lines = [f"  Your kinds of work, last {r['days']} days ({r['prompts']:,} prompts on this machine)", ""]
    if not r["enough"]:
        lines.append(f"  Too few prompts to tell yet (fewer than {MIN_PROMPTS}). Ask again after a week of use.")
        return "\n".join(lines)
    if not r["kinds"]:
        lines.append("  No kind of work stands out. The general techniques apply: /token-coach:cto.")
        return "\n".join(lines)
    kinds = r["kinds"] if everything else r["kinds"][:SHOW_KINDS]
    for k in kinds:
        lines.append(f"  {k['name']}: {k['share']:.0%} of prompts")
        for t in (k["techniques"] if everything else k["techniques"][:SHOW_TIPS]):
            lines.append(f"    - {t['title']}")
            lines.append(f"      {t['fix']}")
        if k.get("job_preset"):
            lines.append(f"    - Price a repeated job: /token-coach:cto job --preset {k['job_preset']} --items N")
        lines.append("")
    if len(kinds) < len(r["kinds"]):
        rest = ", ".join(f"{k['name'].split(' (')[0]} {k['share']:.0%}" for k in r["kinds"][len(kinds):])
        lines.append(f"  Also: {rest}. --all shows their techniques.")
    lines.append("  A prompt can count toward more than one kind. Computed on this machine from your")
    lines.append("  own prompts; only the counts are used and nothing is sent.")
    return "\n".join(lines)


def main():
    a = sys.argv[1:]
    days = next((int(x) for x in a if x.isdigit()), 30)
    r = build(days)
    print(json.dumps(r, indent=1) if "--json" in a else render(r, "--all" in a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
