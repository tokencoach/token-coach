#!/usr/bin/env python3
"""Design-a-task tests: the check catches what makes a multi-agent system
unsafe or wasteful, and the scaffold writes valid files without overwriting.

  python3 tests/test_design.py      exit 1 on any failure
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import design as D  # noqa: E402

EX = os.path.join(ROOT, "playbooks", "design-examples")


def load(name):
    with open(os.path.join(EX, name)) as f:
        return json.load(f)


def levels(spec):
    return [(f["level"], f["agent"]) for f in D.check(spec)["findings"]]


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    asked = load("content-strategist-asked.json")
    rec = load("content-strategist-recommended.json")
    check("both examples pass the schema", not D.validate(asked) and not D.validate(rec))

    lv = levels(asked)
    check("posting without a human is flagged, once per action",
          sum(1 for lvl, _ in lv if lvl == "approval") == 5)
    check("a cloud agent reading local transcripts is flagged", ("privacy", "backlinks") in lv)
    check("live agent-to-agent links are flagged", any(lvl == "shape" and "strategist" in a for lvl, a in lv))
    check("exploratory work on haiku is flagged", ("model", "backlinks") in lv)
    check("mixed work on opus at 360 runs is flagged to split", ("model", "x-writer") in lv)
    check("360 runs a month is flagged", ("cadence", "x-writer") in lv)
    check("safety findings sort first", D.check(asked)["findings"][0]["level"] == "approval")

    lv = levels(rec)
    check("the recommended design has no approval or privacy findings",
          not [x for x in lv if x[0] in ("approval", "privacy")])
    check("third-party tools are still flagged for vetting", ("vetting", "reel-producer") in lv)
    t_asked, t_rec = D.check(asked)["total_tokens"], D.check(rec)["total_tokens"]
    check("totals add up: asked 114.9M, recommended 6.0M",
          t_asked == 114_900_000 and t_rec == 6_000_000)

    twin = copy.deepcopy(rec)
    twin["agents"].append(dict(copy.deepcopy(rec["agents"][1]), name="text-writer-2"))
    check("two agents with the same tools, cadence and runner are flagged to merge",
          any(lvl == "merge" for lvl, _ in levels(twin)))

    det = copy.deepcopy(rec)
    det["agents"][1].update(model="opus", effort="max")
    lv = levels(det)
    check("deterministic work on opus at max effort is flagged twice",
          sum(1 for lvl, a in lv if lvl == "model" and a == "text-writer") == 2)

    bad = {"goal": "x", "agents": [{"name": "Bad Name", "work": "vibes", "talks_to": ["ghost"]}]}
    errs = D.validate(bad)
    check("schema refuses a bad name, an unknown work kind and an unknown agent", len(errs) == 3)

    out = tempfile.mkdtemp(prefix="cto-design-")
    spec_path = os.path.join(out, "spec.json")
    with open(spec_path, "w") as f:
        json.dump(rec, f)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "design.py"), "scaffold", spec_path,
                        os.path.join(out, "d")], capture_output=True, text=True)
    agent = os.path.join(out, "d", ".claude", "agents", "text-writer.md")
    text = open(agent).read() if os.path.exists(agent) else ""
    check("scaffold writes agent files with frontmatter and an alias model",
          r.returncode == 0 and text.startswith("---\nname: text-writer\n") and "\nmodel: sonnet\n" in text)
    check("agent files keep outward actions as drafts", "draft only" in text and "Never post" in text)
    check("an eval case per skill", all(os.path.exists(os.path.join(out, "d", "evals", s, "prompt.md"))
                                        for s in ("x-posts", "threads-posts", "reel-hooks", "reel-script")))
    with open(agent, "w") as f:
        f.write("mine\n")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "design.py"), "scaffold", spec_path,
                    os.path.join(out, "d")], capture_output=True, text=True)
    check("a second scaffold never overwrites the user's file", open(agent).read() == "mine\n")

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
