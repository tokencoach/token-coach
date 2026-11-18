---
description: Every CTO control in one place - on, quiet or off; email digest; status line; rule packs; technique updates; outcome sharing; licence
argument-hint: "[on | quiet | off | email ... | statusline | rules | sync on|off|now | share | team ... | uninstall | license ...]"
allowed-tools: Bash(python3:*), Read, Edit, Write
---

## Current settings (computed locally)

!`echo "PLUGIN_ROOT=${CLAUDE_PLUGIN_ROOT}"; python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings.py" show`

## Your task

**The user said:** $ARGUMENTS

Run scripts with the PLUGIN_ROOT printed above. Where a row says "playbook",
read `PLUGIN_ROOT/playbooks/<name>.md` and follow it: run each !`command` line
yourself with Bash (replacing `${CLAUDE_PLUGIN_ROOT}` with PLUGIN_ROOT and
`$ARGUMENTS` with the rest of their words).

| They said | Do |
|---|---|
| nothing | Show the settings block above in at most 6 lines. Then offer only the two choices that need a decision from them: the status line, and the email digest. |
| `on`, `quiet`, `off` | run `scripts/settings.py level <that>` and relay its one line |
| `email ...` | The easy way first: Claude Code's own plugin settings for CTO (the dialog when the plugin is enabled, or `/plugin` then configure) have four optional email fields, and the password goes into the system's secure store. Otherwise playbook `mailer`, with the rest of their words. **The SMTP password never goes through this chat**: if they offer one, do not relay it; tell them to enter it in Claude Code's plugin settings for CTO (`/plugin`, then configure; it is kept in the system's secure store) or add it to `~/.claude/token-coach/mailer.json` themselves |
| `statusline` | playbook `statusline` (it asks before replacing an existing one) |
| `rules` | playbook `rules` (it shows the exact block and asks before writing) |
| `sync on`, `sync off`, `sync now` | run `scripts/settings.py sync <that>` and relay it. If they ask what it sends: one plain download of a manifest, and the technique and price files when they changed; nothing about them or their usage |
| `plan`, `plan <pro\|max5\|max20\|team\|api\|monthly $>`, `plan auto` | Bare: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/units.py"` and relay its two lines (the plan CTO detected, and whether dollars are shown as a real cost). With a value: run `units.py set-plan <value>`; with `auto`: run `units.py clear-plan`. Say in one line why it matters: on a subscription CTO never shows API-equivalent dollars as a cost |
| `holdout on`, `holdout off` | run `scripts/settings.py holdout <that>` and relay it. If they ask why: CTO holds back 1 tip in 5, unseen, and compares what happened with and without it; that is the only way to show a tip helped rather than coincided with a good week. Safety asks are never held back. Off means every tip shows and CTO can no longer tell which ones work |
| `share` | run `scripts/settings.py share` and show the output. It is the exact report, and showing it sends nothing. Sharing is off unless they turn it on. Ask before turning it on. |
| `share on` / `share off` | run `scripts/settings.py share on` or `share off`. On: the same report goes to tokencoach.dev once a week, counts only, to learn which tips work across people. Off: it stops, and what was sent is deleted. |
| `license ...` | playbook `activate`, with the rest of their words |
| `team ...` | run `scripts/settings.py team` with the rest of their words (`join <code> <name>`, `status`, `preview`, `leave`). Before a join, tell them in one line what it sends: weekly numbers only (sessions, cost, cache and model shares, how often CTO spoke and what worked), never prompts, code or file names; offer `preview` to see the exact JSON. The name is what their team sees and need not be their real name |
| `uninstall` | run `scripts/settings.py uninstall` and show what it would remove (it changes nothing). If they confirm, run `scripts/settings.py uninstall --apply` and relay what it did and where the backups are. Then give them the `claude plugin uninstall` line it prints; that and deleting the data folder are theirs to run |

Never change a setting they did not ask for. Keep every answer to 1 to 3 lines
outside of confirmations.
