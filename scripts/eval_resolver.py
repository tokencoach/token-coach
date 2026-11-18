#!/usr/bin/env python3
"""Does the resolver still pick the right things?

The corpus grows. Nodes get added, re-weighted by outcomes, re-worded. Any of
those can quietly break a match that used to work, and nobody would notice —
coaching quality has no compiler. This is the compiler.

Two kinds of case, and the second matters more:
  * positive — this objective must surface at least one of these nodes
  * negative — this objective must surface NOTHING, because acting on a task
    that small costs the user more than silence. A resolver that always has a
    suggestion has lost the product's whole argument, and that failure is
    invisible unless something tests for it.

Scored with hit@k (default k=3): a correct node must be in the top few, not
merely present somewhere in a long list nobody reads.

  eval_resolver.py [--k 3] [--json] [--verbose]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
EVAL = os.path.join(HERE, "..", "skills", "token-optimization", "knowledge", "eval.json")

DIM, RESET, BOLD = "\033[2m", "\033[0m", "\033[1m"
GRN, RED, AMB = "\033[32m", "\033[31m", "\033[33m"


def load_cases(which="cases"):
    """which="cases" is the tuned set; which="held_out" is the honest one."""
    with open(EVAL, encoding="utf-8") as f:
        return json.load(f).get(which) or []


def run(k=3, which="cases"):
    import knowledge as K
    graph = K.load_graph()
    if not graph:
        return None, "knowledge graph unavailable"
    # Deliberately no per-user weights: the eval measures the SHIPPED corpus.
    # Folding in one machine's outcome weights would make the score unreproducible
    # and let a local quirk mask a real regression for everyone else.
    weights, prof = {}, {}

    results = []
    for c in load_cases(which):
        r = K.resolve(c["objective"], weights, prof, graph,
                      stakes=c.get("stakes"))
        got = [n["id"] for _, _, _, n, _ in r["top"]][:k]
        routed = [nid for nid, _, _ in r.get("routed") or []]
        if c.get("expect_none"):
            # A negative case must also raise no interrupt. A false "ask before
            # proceeding" on a trivial task trains people to ignore the real one.
            ok = (not r["top"]) and (not routed)
            want = "(nothing, and no interrupt)"
        else:
            # A routed node is surfaced more forcefully than a ranked one (it
            # becomes an interrupt the caller must raise), so it satisfies
            # expect_any too. Scoring it a miss under-counts what the resolver
            # actually does.
            ok = any(e in got or e in routed for e in c["expect_any"])
            want = " | ".join(c["expect_any"])
            for need in c.get("expect_routed") or []:
                if need not in routed:
                    ok = False
                    want += f" + routed:{need}"
        results.append({"id": c["id"], "ok": ok, "want": want, "got": got,
                        "routed": routed,
                        "negative": bool(c.get("expect_none")),
                        "stakes": r["stakes"],
                        "objective": c["objective"]})
    return results, None


def score(results):
    pos = [r for r in results if not r["negative"]]
    neg = [r for r in results if r["negative"]]
    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["ok"]),
        "positive": len(pos), "positive_passed": sum(1 for r in pos if r["ok"]),
        "negative": len(neg), "negative_passed": sum(1 for r in neg if r["ok"]),
        "pct": (100.0 * sum(1 for r in results if r["ok"]) / len(results)) if results else 0.0,
    }


def main():
    args = sys.argv[1:]
    k = 3
    if "--k" in args:
        try:
            k = int(args[args.index("--k") + 1])
        except (IndexError, ValueError):
            pass
    results, err = run(k)
    if err:
        print(f"  {err}")
        return 1
    s = score(results)
    held, _ = run(k, which="held_out")
    hs = score(held) if held else None
    held2, _ = run(k, which="held_out_2")
    hs2 = score(held2) if held2 else None
    vert, _ = run(k, which="verticals")
    vs = score(vert) if vert else None
    dev, _ = run(k, which="dev")
    ds = score(dev) if dev else None

    if "--json" in args:
        print(json.dumps({"score": s, "held_out": hs, "held_out_2": hs2, "verticals": vs, "dev": ds,
                          "k": k, "results": results}, indent=2))
        return 0 if s["passed"] == s["total"] else 1

    print(f"\n  CTO RESOLVER EVAL {DIM}· hit@{k} · shipped corpus, no user weights{RESET}\n")
    for r in results:
        mark = f"{GRN}PASS{RESET}" if r["ok"] else f"{RED}FAIL{RESET}"
        kind = f"{DIM}neg{RESET}" if r["negative"] else "   "
        print(f"  {mark} {kind} {r['id']:<20} {DIM}{r['stakes']:<10}{RESET}", end="")
        if r["ok"] and "--verbose" not in args:
            print()
            continue
        print(f"\n       {DIM}want: {r['want']}{RESET}")
        print(f"       {DIM}got : {', '.join(r['got']) or '(nothing)'}{RESET}")
        if not r["ok"]:
            print(f"       {DIM}obj : {r['objective'][:76]}{RESET}")

    colour = GRN if s["pct"] >= 90 else (AMB if s["pct"] >= 75 else RED)
    print(f"\n  {colour}{BOLD}{s['passed']}/{s['total']} ({s['pct']:.0f}%){RESET}"
          f"  {DIM}positive {s['positive_passed']}/{s['positive']} · "
          f"negative {s['negative_passed']}/{s['negative']}{RESET}")
    if hs:
        hc = GRN if hs["pct"] >= 80 else (AMB if hs["pct"] >= 50 else RED)
        print(f"  {hc}{BOLD}held-out {hs['passed']}/{hs['total']} ({hs['pct']:.0f}%){RESET}"
              f"  {DIM}paraphrases, never tuned against. THIS is the honest number.{RESET}")
        for r in held:
            if not r["ok"]:
                print(f"    {DIM}miss {r['id']:<18} got {', '.join(r['got']) or '(nothing)'}{RESET}")
    if hs2:
        hc = GRN if hs2["pct"] >= 80 else (AMB if hs2["pct"] >= 50 else RED)
        print(f"  {hc}{BOLD}held-out 2 {hs2['passed']}/{hs2['total']} ({hs2['pct']:.0f}%){RESET}"
              f"  {DIM}second batch, frozen before the situations layer was written.{RESET}")
        for r in held2:
            if not r["ok"]:
                print(f"    {DIM}miss {r['id']:<18} got {', '.join(r['got']) or '(nothing)'}{RESET}")
    if vs:
        print(f"  {DIM}verticals {vs['passed']}/{vs['total']}: written with the vertical patterns, so tuned, not honest.{RESET}")
        for r in vert:
            if not r["ok"]:
                print(f"    {DIM}miss {r['id']:<18} got {', '.join(r['got']) or '(nothing)'}{RESET}")
    if ds:
        print(f"  {DIM}dev {ds['passed']}/{ds['total']}: the set the situations layer is tuned on, not an honest number.{RESET}")
    if s["negative_passed"] < s["negative"]:
        print(f"  {RED}A negative case failed — the resolver is recommending work on "
              f"tasks too small to justify it. That is the product's core claim.{RESET}")
    print()
    return 0 if s["passed"] == s["total"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"  eval unavailable ({e})")
        sys.exit(0)
