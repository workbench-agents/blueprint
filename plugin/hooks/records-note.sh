#!/bin/sh
# Claude Code runs this at the start of a session, again after a compaction, which drops what it said before, and at the
# start of each subagent, which sees nothing a session start said: its one argument names the event, SessionStart or
# SubagentStart, as the reply must.
# In a repository that holds Blueprint records it tells Claude that they change only through the blueprint command;
# anywhere else it says nothing. Like every hook, it needs only the shell and POSIX tools: no uv, no Python.

# The repository is the first folder above the session's that holds .git, as the CLI finds it.
root=$(pwd -P) || exit 0
while [ ! -e "$root/.git" ]; do
  [ -z "$root" ] && exit 0
  root=${root%/*}
done

# A record is a folder that holds record.json, anywhere beneath blueprint/.
found=$(find "$root/blueprint" -name record.json -type f 2>/dev/null | head -n 1)
[ -n "$found" ] || exit 0

context="This repository keeps its design in Blueprint records, in the blueprint/ folder at its root. Records change only through the blueprint command (blueprint unit create, unit revise, unit remove, outline revise, record create, record remove), never by editing their files, and blueprint record validate checks them after a change. The skill blueprint:records says how."

case ${1:-SessionStart} in SubagentStart) event=SubagentStart ;; *) event=SessionStart ;; esac
printf '{"hookSpecificOutput": {"hookEventName": "%s", "additionalContext": "%s"}}\n' "$event" "$context"
