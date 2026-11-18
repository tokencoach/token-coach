#!/usr/bin/env python3
"""Kinds of work (verticals), job presets, and redo detection in the live advisor.

Each runs against a made-up home folder, so the result never depends on this
machine's own history or settings.

  python3 tests/test_verticals_rework.py      exit 1 on any failure
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import rework as R  # noqa: E402
import verticals as V  # noqa: E402


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z"


def home_with_prompts(texts):
    h = tempfile.mkdtemp(prefix="cto-vert-")
    proj = os.path.join(h, ".claude", "projects", "-demo")
    os.makedirs(proj)
    now = time.time() - 3600
    with open(os.path.join(proj, "s1.jsonl"), "w") as f:
        for i, t in enumerate(texts):
            f.write(json.dumps({"type": "user", "timestamp": iso(now + i),
                                "message": {"role": "user", "content": t}}, separators=(",", ":")) + "\n")
    return h


def run(script, home, args=(), stdin=None):
    e = dict(os.environ, HOME=home, TOKEN_COACH_NO_HOLDOUT="1")
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], env=e,
                       capture_output=True, text=True, cwd=home, input=stdin)
    return p.returncode, p.stdout, p.stderr


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    # ---- verticals: classification is deterministic and multi-label ----
    check("a contract PDF prompt is documents", "documents" in V.classify("summarise the indemnity clause in this contract pdf"))
    check("a CSV prompt is data", V.classify("find the top cohort in this csv") == ["data"])
    check("a prompt can be two kinds", set(V.classify("fix the bug in the script that parses invoices")) >= {"code", "documents"})
    check("small talk is no kind", V.classify("thanks, that is great") == [])

    counts, matched, total = V.split(["read this contract pdf"] * 6 + ["write a linkedin post"] * 3 + ["hello"])
    rec = V.recommend(counts, matched)
    check("split counts every prompt", total == 10 and matched == 9)
    check("kinds are ranked by share", [k["id"] for k in rec][:2] == ["documents", "writing"])
    check("documents leads with the PDF technique", rec[0]["techniques"][0]["id"] == "pdf-pages-cost")
    check("every recommended technique exists in the library", all(t["fix"] for k in rec for t in k["techniques"]))
    check("every vertical names only real techniques", not [n for v in V.VERTICALS for n in v["nodes"]
                                                             if n not in {x["id"] for x in __import__("knowledge").load_graph()["nodes"]}])

    h = home_with_prompts(["tag these 5000 support tickets by topic"] * 15 + ["review this contract pdf"] * 10)
    rc, out, err = run("verticals.py", h, ["30", "--json"])
    r = json.loads(out or "{}")
    check("the view reads local prompts", rc == 0 and r.get("prompts") == 25)
    check("a jobs-heavy user is offered the job planner", any(k.get("job_preset") == "classify" for k in r.get("kinds", [])))
    rc, out, _ = run("verticals.py", h, ["30"])
    check("the plain view says nothing is sent", "nothing is sent" in out)
    h2 = home_with_prompts(["fix the bug"] * 5)
    rc, out, _ = run("verticals.py", h2, ["30"])
    check("too few prompts says so instead of guessing", "Too few prompts" in out)

    # ---- job presets ----
    rc, out, _ = run("job_plan.py", h, ["--preset", "classify", "--items", "1000", "--json"])
    p = json.loads(out or "{}")
    check("a preset fills in the job shape", rc == 0 and p.get("preset", {}).get("name") == "classify")
    rc, out, _ = run("job_plan.py", h, ["--preset", "classify", "--items", "1000", "--item", "999", "--json"])
    check("an explicit size overrides the preset", rc == 0 and '"item": 999' in out.replace(" ", "").replace('"item":999', '"item": 999'))
    rc, out, _ = run("job_plan.py", h, ["--preset", "nonsense"])
    check("an unknown preset lists the real ones", rc == 2 and "classify" in out)
    rc, out, _ = run("job_plan.py", h, ["--preset", "summarize"])
    check("the plain preset view says the sizes are typical", "Typical sizes, not yours" in out)

    # ---- redo detection ----
    check("'no, that's not what I meant' is a correction", R.detect("no, that's not what I meant") == "correction")
    check("'still failing' is a correction", R.detect("still failing on the same test") == "correction")
    check("a bare 'try again' is not a redo", R.detect("Try again") is None)
    check("'no option to add' is not a correction", R.detect("no option to add the DNS record here") is None)
    a = "please make the pricing table compare monthly and yearly plans for every tier"
    b = "make the pricing table compare the monthly plans and yearly plans for each tier please"
    check("a rephrase of the last prompt is a redo", R.detect(b, R.word_hashes(a)) == "rephrase")
    check("an exact repeat is a retry, not a redo", R.detect(a, R.word_hashes(a)) is None)
    check("an unrelated prompt is not a redo", R.detect("write the weekly report for the team now please today", R.word_hashes(a)) is None)
    check("no prompt text is kept, only hashes", all(len(x) == 10 for x in R.word_hashes(a)))
    check("'still' redos get the check-first fix", R.fix_for("still the same error")[0] == "still-failing")
    check("redos naming no file get point-at-source", R.fix_for("no, wrong output")[0] == "point-at-source")
    check("redos naming a file get say-what-right-is", R.fix_for("no, check src/app.py for the header")[0] == "say-what-right-is")

    # ---- the live advisor fires once, on the second redo ----
    h3 = tempfile.mkdtemp(prefix="cto-live-")
    os.makedirs(os.path.join(h3, ".claude", "token-coach"))
    with open(os.path.join(h3, ".claude", "token-coach", "config.json"), "w") as f:
        json.dump({"level": "on", "holdout": False}, f)

    def prompt(text):
        rc, out, _ = run("live_advisor.py", h3, stdin=json.dumps({"session_id": "rw1", "prompt": text}))
        return out

    o1 = prompt("build the signup form with email and password fields and validation")
    o2 = prompt("no, that's not what I meant, the form is wrong")
    o3 = prompt("no, still not right, the button is missing")
    o4 = prompt("no, wrong again, the labels are off")
    check("the first redo is silent", "redo" not in o2)
    check("the second redo names the fix", "redo" in o3 and "THE FIX" in o3)
    check("it fires once per session", "redo" not in o4)
    log = json.load(open(os.path.join(h3, ".claude", "token-coach", "rework.json")))
    day = list(log.values())[0]
    check("redos are counted per day, without text", day["prompts"] == 4 and day["reworks"] == 3)
    _ = o1

    # ---- the weekly digest shows the redo rate once there is enough to say ----
    rc, out, _ = run("rework.py", h3, ["7"])
    check("the redo count reads back", rc == 0 and "3 of 4 prompts" in out)
    import weekly_digest as W
    os.environ["HOME"] = h3
    import importlib
    importlib.reload(R)
    check("the digest stays quiet under 20 prompts", W.redo_line() is None)
    for _ in range(20):
        R.log(None)
    line = W.redo_line() or ""
    check("the digest shows the redo rate with 20+ prompts", "3 of 24 prompts redid" in line)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
