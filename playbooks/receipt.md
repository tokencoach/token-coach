---
description: Render your shareable CTO savings receipt from graded ROI-ledger wins
argument-hint: "[--days N] [--out FILE] [--theme dark|light]"
allowed-tools: Read, Write, Bash(python3:*)
---

The user wants their savings receipt: **$ARGUMENTS**

The receipt is the shareable word-of-mouth card: an on-brand SVG carrying only a GRADED savings number (the conservative low bound from the ROI ledger, never raw cache noise) plus the CTO mark. Deterministic, rendered locally, nothing is transmitted — the user chooses whether to share it.

1. First check whether there is anything honest to show: run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receipt.py" --json $ARGUMENTS` and read `shareable`.
   - If `shareable` is false → tell the user there are no graded savings to put on a receipt yet (CTO renders one once the ROI ledger has verified wins). Stop. NEVER invent or estimate a number.
2. If `shareable` is true → run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receipt.py" $ARGUMENTS --out cto-receipt.svg`
   (respect a user-supplied `--out`), then tell them the path and that they can post it. The card shows dollars saved (the graded figure); it never shows prompts, code, or total spend.

Keep the response to 2-3 lines. The number comes only from the ledger — never fabricate it.
