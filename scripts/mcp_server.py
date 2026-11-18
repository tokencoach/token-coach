#!/usr/bin/env python3
"""CTO as an MCP server — the matcher, everywhere.

Why this exists: the plugin reaches Claude Code users only, and it ships the
resolver as plaintext on every subscriber's machine. MCP reaches every client
that speaks the protocol, and it is the shape in which the matcher can later
move behind an API without a single transcript ever leaving the user's machine.

Design rules it holds to:
  * Zero dependencies. Pure stdlib, like the rest of CTO, so `pip install`
    is never a precondition for someone trying the product.
  * Shells out to the scripts' documented --json CLI rather than importing
    their internals. The CLI is the stable contract; internals belong to
    whoever is editing that file this week.
  * Analysis stays local. Every tool reads this machine's own transcripts.
    Nothing is transmitted. That is the one rule that survives every change
    of shape.
  * Tools describe when NOT to call them, because the product's whole claim
    is knowing when not to act — and an MCP client picks tools by description.

Transport: stdio, line-delimited JSON-RPC 2.0.
Run directly to smoke-test:  mcp_server.py --selftest
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOCOL = "2024-11-05"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def version():
    try:
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json"),
                  encoding="utf-8") as f:
            return json.load(f).get("version", "0")
    except (OSError, ValueError):
        return "0"


def run(script, args, timeout=30):
    """→ plain text. Never raises: an MCP tool that throws kills the client's
    turn, and a degraded answer beats a dead session."""
    try:
        p = subprocess.run([sys.executable, os.path.join(HERE, script)] + args,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"({script} timed out after {timeout}s)"
    except Exception as e:
        return f"({script} could not run: {e})"
    out = ANSI.sub("", (p.stdout or "").strip())
    err = ANSI.sub("", (p.stderr or "").strip())
    if not out and err:
        return err
    return out or f"({script} produced no output)"


# --------------------------------------------------------------- the tools

TOOLS = [
    {
        "name": "cto_task",
        "title": "Coach a task",
        "annotations": {"title": "Coach a task", "readOnlyHint": True,
                        "destructiveHint": False, "openWorldHint": False},
        "description": (
            "Given what the user is about to do (a goal or a draft prompt), returns "
            "the techniques worth applying at this task's size, what to skip, any "
            "step to confirm with the user before it runs (irreversible or "
            "customer-facing), and which parts of the prompt are missing. Heavy "
            "techniques are withheld from small tasks, so for a trivial one-off it "
            "returns that nothing is worth doing. Use before planning a non-trivial "
            "task, or when the user asks how to do something more cheaply or better."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "work": {"type": "string",
                         "description": "The goal or draft prompt, in the user's own words."},
                "stakes": {"type": "string", "enum": ["throwaway", "standard", "crucial"],
                           "description": "Omit to infer from the text. throwaway = quick/"
                                          "one-off, crucial = production/irreversible/"
                                          "customer-facing."},
            },
            "required": ["work"],
        },
    },
    {
        "name": "cto_status",
        "title": "Usage status",
        "annotations": {"title": "Usage status", "readOnlyHint": True,
                        "destructiveHint": False, "openWorldHint": False},
        "description": (
            "Reports the user's Claude Code usage from this machine's own session "
            "logs: spend, what moved this week and why, whether anything is worth "
            "optimising (headroom), and whether past advice measurably helped. "
            "Savings from Claude Code's automatic prompt caching are never counted. "
            "Views: spend, trends, digest, worth, headroom, journey, skill; omit for "
            "an overview. Use when the user asks about spend or efficiency."),
        "inputSchema": {"type": "object", "properties": {
            "view": {"type": "string",
                     "enum": ["spend", "trends", "digest", "worth", "headroom", "journey", "skill"],
                     "description": "Omit for the overview."}}},
    },
    {
        "name": "cto_plan",
        "title": "Plan check",
        "annotations": {"title": "Plan check", "readOnlyHint": True,
                        "destructiveHint": False, "openWorldHint": False},
        "description": (
            "Compares the user's API-equivalent Claude Code consumption and peak "
            "5-hour burst against what they pay, and says whether to keep, upgrade, "
            "downgrade or leave their plan. Use when the user asks about their plan, "
            "subscription or tier, or whether they pay too much."),
        "inputSchema": {"type": "object", "properties": {
            "pay": {"type": "number", "description": "What they pay per month, USD."},
            "on_api": {"type": "boolean", "description": "True if pay-as-you-go API, not a subscription."},
            "days": {"type": "integer", "description": "Lookback, default 30."}}},
    },
]

TOOLS.append({
    "name": "cto_job",
    "title": "Plan a repeated job",
    "annotations": {"title": "Plan a repeated job", "readOnlyHint": True,
                    "destructiveHint": False, "openWorldHint": False},
    "description": (
        "For one request shape run many times through the Claude API (classify, extract, "
        "tag, grade, summarise a backlog): prices it per model with the shared part cached "
        "and, if results can wait, in a half-price batch, with the check to run before "
        "moving to a cheaper model. Use for a bulk or recurring job, not a single request."),
    "inputSchema": {"type": "object", "required": ["items", "shared_tokens", "item_tokens", "output_tokens"],
                    "properties": {
        "items": {"type": "integer", "description": "How many requests the job makes."},
        "shared_tokens": {"type": "integer", "description": "Tokens identical in every request."},
        "item_tokens": {"type": "integer", "description": "Tokens unique to one request."},
        "output_tokens": {"type": "integer", "description": "Tokens in one reply."},
        "can_wait": {"type": "boolean", "description": "True if nobody needs the answers within the hour."},
        "current_model": {"type": "string", "description": "The model the job runs on today."}}},
})

VIEWS = {"spend": ("usage_report.py", ["month"]), "trends": ("trends.py", []),
         "digest": ("weekly_digest.py", []), "worth": ("value_report.py", []),
         "headroom": ("headroom.py", []), "journey": ("journey.py", []),
         "skill": ("proficiency.py", [])}


NO_HISTORY = ("No Claude Code history on this machine, so there is nothing to report on "
              "spend or plans here: those read Claude Code's own session logs. The task "
              "check works in any tool: call cto_task with what you are about to do.")


def has_claude_history():
    import glob
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    return bool(glob.glob(os.path.join(root, "*", "*.jsonl")))


def call_tool(name, args):
    args = args or {}
    # names from before the 0.37 consolidation keep working, unlisted
    legacy = {"cto_resolve": "cto_task", "cto_prompt_check": "cto_task",
              "cto_plan_check": "cto_plan", "cto_report": "cto_status",
              "cto_headroom": "cto_status", "cto_journey": "cto_status",
              "cto_worth_it": "cto_status"}
    view_for = {"cto_report": "spend", "cto_headroom": "headroom",
                "cto_journey": "journey", "cto_worth_it": "worth"}
    if name in legacy:
        if name in view_for:
            args = dict(args, view=view_for[name])
        if name in ("cto_resolve", "cto_prompt_check"):
            args = dict(args, work=args.get("objective") or args.get("prompt") or "",
                        only="resolve" if name == "cto_resolve" else "prompt")
        name = legacy[name]

    if name == "cto_task":
        text = (args.get("work") or "").strip()
        if not text:
            return "work is required", True
        stakes = ["--stakes", args["stakes"]] if args.get("stakes") else []
        parts = []
        if args.get("only") != "prompt":
            parts.append(run("knowledge.py", ["resolve", text] + stakes))
        if args.get("only") != "resolve":
            parts.append(run("knowledge.py", ["prompt-design", text] + stakes))
        return "\n\n".join(parts), False
    if name == "cto_job":
        try:
            argv = ["--items", str(int(args["items"])), "--shared", str(int(args.get("shared_tokens") or 0)),
                    "--item", str(int(args.get("item_tokens") or 0)), "--output", str(int(args.get("output_tokens") or 0))]
        except (KeyError, TypeError, ValueError):
            return "items, shared_tokens, item_tokens and output_tokens are required numbers", True
        if args.get("can_wait"):
            argv.append("--wait")
        if args.get("current_model"):
            argv += ["--now", str(args["current_model"])[:80]]
        return run("job_plan.py", argv), False
    if name in ("cto_status", "cto_plan") and not has_claude_history():
        return NO_HISTORY, False
    if name == "cto_status":
        view = args.get("view")
        if view:
            if view not in VIEWS:
                return f"unknown view: {view}", True
            script, fixed = VIEWS[view]
            return run(script, fixed), False
        return run("journey.py", []) + "\n\n" + run("weekly_digest.py", []), False
    if name == "cto_plan":
        argv = ["--days", str(int(args.get("days") or 30))]
        if args.get("on_api"):
            argv.append("--api")
        elif args.get("pay"):
            argv += ["--pay", str(float(args["pay"]))]
        return run("plan_advisor.py", argv), False
    return f"unknown tool: {name}", True


# ------------------------------------------------------------- the protocol

def handle(msg):
    """→ response dict, or None for a notification."""
    method, mid = msg.get("method"), msg.get("id")

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "initialize":
        client = (msg.get("params") or {}).get("protocolVersion")
        return ok({
            # Echo the client's version when it offers one: an older client that
            # gets a newer version back will refuse the handshake entirely.
            "protocolVersion": client or PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "cto", "version": version()},
        })
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        p = msg.get("params") or {}
        text, is_err = call_tool(p.get("name"), p.get("arguments"))
        return ok({"content": [{"type": "text", "text": text}], "isError": is_err})
    if mid is None:
        return None                      # unknown notification: stay silent
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue                     # malformed frame: ignore, never crash
        if not isinstance(msg, dict):    # batches and bare values are not requests here
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "invalid request: expected one JSON object per line"}}) + "\n")
            sys.stdout.flush()
            continue
        try:
            resp = handle(msg)
        except Exception as e:
            resp = ({"jsonrpc": "2.0", "id": msg.get("id"),
                     "error": {"code": -32603, "message": str(e)[:200]}}
                    if msg.get("id") is not None else None)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def selftest():
    frames = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": PROTOCOL}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "cto_task",
                    "arguments": {"work": "quick one-off rename script"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "cto_task",
                    "arguments": {"work": "migrate the payments table",
                                  "stakes": "crucial"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "cto_resolve",
                    "arguments": {"objective": "migrate the payments table"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "cto_nonexistent", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 6, "method": "bogus/method"},
    ]
    for f in frames:
        r = handle(f)
        label = f.get("method")
        if r is None:
            print(f"  {label:<28} -> (no response, correct for a notification)")
            continue
        if "error" in r:
            print(f"  {label:<28} -> error {r['error']['code']}: {r['error']['message']}")
            continue
        res = r["result"]
        if "tools" in res:
            print(f"  {label:<28} -> {len(res['tools'])} tools: "
                  f"{', '.join(t['name'] for t in res['tools'])}")
        elif "content" in res:
            head = res["content"][0]["text"].strip().splitlines()
            a = (f.get("params") or {}).get("arguments", {}); arg = a.get("work") or a.get("objective") or ""
            print(f"  {label:<28} -> [{'ERR' if res.get('isError') else 'ok'}] "
                  f"{arg[:34]!r}")
            for ln in head[:3]:
                print(f"       {ln[:88]}")
        else:
            print(f"  {label:<28} -> {json.dumps(res)[:80]}")


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        selftest()
    else:
        try:
            serve()
        except (KeyboardInterrupt, BrokenPipeError):
            pass
    sys.exit(0)
