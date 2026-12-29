#!/bin/sh
# Claude Code runs this at the start of a session, again after a compaction, which drops what it said before, and at the
# start of each subagent, which sees nothing a session start said: its one argument names the event, SessionStart or
# SubagentStart, as the reply must.
# In a repository that holds Blueprint records it tells Claude that they change only through the blueprint command, and
# to link the units it builds; anywhere else it says nothing. It names no command, as those are the pinned release's (the skills show them). Like every hook, it needs only the shell and POSIX tools: no uv, no Python.
. "$(dirname -- "$0")/../lib/common.sh"

root=$(repo_root) && holds_records "$root" || exit 0

context="This repository keeps its design in Blueprint records, in the blueprint/ folder at its root. Records change only through the blueprint command, never by editing their files. The skill blueprint:records says how. When a change builds or alters what a unit describes, link the unit to its code and tests in the same pull request: start the skill blueprint:sync with the name of the unit."

case ${1:-SessionStart} in SubagentStart) event=SubagentStart ;; *) event=SessionStart ;; esac
printf '{"hookSpecificOutput": {"hookEventName": "%s", "additionalContext": "%s"}}\n' "$event" "$context"
