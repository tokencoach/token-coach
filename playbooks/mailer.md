---
description: Configure or trigger email delivery of the weekly digest — status, credentials, on/off, test send
argument-hint: "[status|set k=v ...|on|off|test|send]"
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/entitlement.py" gate digest`

If the line above starts with BLOCKED, relay it to the user verbatim and stop — do not perform the task. Otherwise ignore it entirely (it will be empty) and continue.

The user wants to manage digest email delivery: **$ARGUMENTS**

The mailer is opt-in SMTP delivery for the same content `/token-coach:cto this week` prints in-session — off by default, and running `/token-coach:cto this week` never sends email on its own; only this command and the weekly schedule do. Credentials live in `~/.claude/token-coach/mailer.json` (chmod 600) or matching `TOKEN_COACH_SMTP_HOST/PORT/USER/PASS` and `TOKEN_COACH_DIGEST_TO` env vars — env vars win if both are set.

**The SMTP password never goes through this command.** `scripts/mailer.py set` deliberately ignores a `pass=` argument (it would otherwise pass through this chat/transcript on its way to the file). If the user tries to give you a password, don't relay it anywhere — tell them to either enter it in Claude Code's plugin settings for CTO (`/plugin`, then configure; it is kept in the system's secure store), or open `~/.claude/token-coach/mailer.json` themselves and add `"pass": "..."`. For Gmail specifically, that has to be an **app password** (myaccount.google.com/apppasswords), not the account password — Gmail rejects plain SMTP auth otherwise.

- **no argument / status** → run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mailer.py" status` and relay its output. If fields are missing, explain the two ways to set them (env var, or `set` for non-password fields) using what `status` printed.
- **set k=v k=v ...** → strip the leading `set` from $ARGUMENTS and run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mailer.py" set <remaining args>`. Only `host=`, `port=`, `user=`, `to=` do anything; relay the script's own message if a `pass=` was included.
- **on / off** → run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mailer.py" on` (or `off`). If turning on and the script notes missing fields, say so plainly — don't claim it's live.
- **test** → this sends a real email. Confirm with the user first (name the `to` address from `status`), then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mailer.py" test` and relay the result. Recommend this before ever turning relying on `send`/the weekly schedule.
- **send** → this sends a real email right now, outside the weekly schedule. Confirm with the user first, same as `test`, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mailer.py" send`.

If the intent doesn't match any of the above, show `status` and ask what they want.

Keep the response to 2-4 lines outside of confirmations.
