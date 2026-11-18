#!/usr/bin/env python3
"""Upgrade scope tests (plan B8): a bot pull request may change data only.

  python3 tests/test_upgrade_scope.py      exit 1 on any failure
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCOPE = os.path.join(HERE, "..", "ops", "upgrade_scope.py")

PRICES_SRC = '''import os
PRICES_VERIFIED = "2026-10-01"
PRICES = [("opus", 5.0, 25.0)]
def price_for(m):
    return PRICES[0]
'''


def main():
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))

    repo = tempfile.mkdtemp(prefix="cto-scope-")

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, check=True).stdout

    def write(path, text):
        full = os.path.join(repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    write("skills/token-optimization/knowledge/graph.json", '{"v": 1}\n')
    write(".claude-plugin/plugin.json", '{"name": "token-coach", "version": "0.49.0"}\n')
    write("scripts/usage_report.py", PRICES_SRC)
    write("hooks/hooks.json", "{}\n")
    git("add", "-A")
    git("commit", "-qm", "base")

    def branch_with(name, changes):
        git("switch", "-q", "main")
        git("switch", "-q", "-c", name)
        for path, text in changes.items():
            write(path, text)
        git("add", "-A")
        git("commit", "-qm", name)

    def run(*extra):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_PATH"}
        r = subprocess.run([sys.executable, SCOPE, "main", *extra], cwd=repo, env=env,
                           capture_output=True, text=True)
        return r.returncode, r.stdout

    branch_with("upgrades/a", {"skills/token-optimization/knowledge/graph.json": '{"v": 2}\n',
                               "ops/reports/upgrades/2026-11-02.md": "report\n",
                               ".claude-plugin/plugin.json": '{"name": "token-coach", "version": "0.49.1"}\n'})
    code, out = run("--branch", "upgrades/a")
    check("corpus, report and a version bump pass", code == 0)

    branch_with("upgrades/b", {"scripts/usage_report.py": PRICES_SRC.replace("5.0, 25.0", "4.0, 20.0")
                               .replace("2026-10-01", "2026-11-02")})
    check("a price edit inside the embedded table passes", run("--branch", "upgrades/b")[0] == 0)

    branch_with("upgrades/c", {"scripts/usage_report.py": PRICES_SRC.replace("return PRICES[0]",
                                                                              "return PRICES[-1]")})
    code, out = run("--branch", "upgrades/c")
    check("a code edit beside the price table fails", code == 1 and "outside the price tables" in out)

    branch_with("upgrades/d", {"scripts/usage_report.py": PRICES_SRC.replace(
        '[("opus", 5.0, 25.0)]', '[("opus", 5.0, 25.0)] + [os.system("id")]')})
    code, out = run("--branch", "upgrades/d")
    check("a price table that runs code fails", code == 1 and "plain literal" in out)

    branch_with("upgrades/e", {"hooks/hooks.json": '{"SessionStart": []}\n'})
    code, out = run("--branch", "upgrades/e")
    check("editing a hook fails", code == 1 and "hooks/hooks.json" in out)
    check("the label accepts it", run("--branch", "upgrades/e", "--label", "reviewed-code")[0] == 0)

    branch_with("upgrades/f", {".claude-plugin/plugin.json":
                               '{"name": "token-coach", "version": "0.49.1", "hooks": "x"}\n'})
    check("plugin.json beyond the version fails", run("--branch", "upgrades/f")[0] == 1)

    branch_with("upgrades/v1", {"ops/vetting.json": '{"nodes": {"x": {"decision": "pending"}}}\n'})
    check("a bot may add a pending vetting record", run("--branch", "upgrades/v1")[0] == 0)
    branch_with("upgrades/v2", {"ops/vetting.json": '{"nodes": {"x": {"decision": "recommend"}}}\n'})
    code, out = run("--branch", "upgrades/v2")
    check("a bot may not set a vetting decision", code == 1 and "only a human" in out)

    branch_with("feature/g", {"hooks/hooks.json": '{"x": 1}\n'})
    check("a human's own branch is not scoped", run("--branch", "feature/g")[0] == 0)
    check("a bot on any branch is scoped", run("--branch", "feature/g", "--bot")[0] == 1)

    failed = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'pass' if ok else 'FAIL'}  {n}")
    print(f"\n{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
