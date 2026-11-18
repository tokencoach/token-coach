#!/usr/bin/env python3
"""Corpus rollback: the old content comes back ABOVE every released version,
and an install that already has the bad version really does take it.

  python3 tests/test_rollback.py      exit 1 on any failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "ops"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    home = tempfile.mkdtemp(prefix="cto-rollback-home-")
    os.environ["HOME"] = home
    os.environ.pop("TOKEN_COACH_OFFLINE", None)
    import corpus
    import rollback_corpus as RB

    repo = tempfile.mkdtemp(prefix="cto-rollback-")
    know = os.path.join(repo, RB.REL)
    shutil.copytree(os.path.join(ROOT, RB.REL), know)

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, check=True).stdout

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    git("add", "-A")
    git("commit", "-qm", "good")
    good = git("rev-parse", "HEAD").strip()

    def graph():
        with open(os.path.join(know, "graph.json")) as f:
            return json.load(f)

    good_ids = {n["id"] for n in graph()["nodes"]}
    start = corpus.version_of(graph())

    # a bad release: a wrong fix on one node, published and shipped
    bad = graph()
    bad["nodes"][0]["fix"] = "Run this deliberately wrong advice on every task."
    with open(os.path.join(know, "graph.json"), "w") as f:
        json.dump(bad, f, indent=2)
    check("the bad release publishes", not corpus.publish(know))
    bad_version = corpus.version_of(graph())
    git("add", "-A")
    git("commit", "-qm", "bad")

    # an install has taken the bad release
    url = "file://" + know.replace(" ", "%20") + "/"
    corpus.BUNDLED = os.path.join(tempfile.mkdtemp(), "none")
    st = corpus.sync(url=url, force=True)
    synced = os.path.join(home, ".claude", "token-coach", "corpus", "graph.json")
    with open(synced) as f:
        check("an install has the bad version", json.load(f)["nodes"][0]["fix"].startswith("Run this") and st["status"] == "updated")

    version, errs = RB.restore(good, repo=repo)
    check("rollback succeeds", not errs)
    check(f"it lands above the bad release ({bad_version} -> {version})", version == bad_version + 1)
    check("the bad text is gone", "deliberately wrong" not in json.dumps(graph()))
    check("the good content is back", {n["id"] for n in graph()["nodes"]} == good_ids)
    ok, detail = corpus.check(url)
    check(f"the result verifies as a sync would ({detail})", ok)

    st = corpus.sync(url=url, force=True)
    with open(synced) as f:
        got = json.load(f)
    check("the install takes the rollback", st["status"] == "updated" and "deliberately wrong" not in json.dumps(got))
    check("and now sits at the new version", corpus.version_of(got) == version)

    # what a plain revert would have done: installs ignore it
    plain = graph()
    plain["corpus_version"] = start
    check("(why this exists) a restore under the old version would be below the install",
          corpus.version_of(plain) < corpus.version_of(got))

    # refusal leaves everything alone
    before = open(os.path.join(know, "graph.json")).read()
    _, errs = RB.restore("no-such-ref", repo=repo)
    check("a bad ref is refused", errs)
    check("and changes nothing", open(os.path.join(know, "graph.json")).read() == before)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
