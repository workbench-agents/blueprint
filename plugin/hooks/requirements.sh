#!/bin/sh
# Claude Code runs this at the start of a session. When something Blueprint needs is missing, uv, git or a supported
# system, it shows the user one note and tells Claude the same, each line with its fix; when all is well it prints
# nothing. It never fails the session, and, like every hook, needs only the shell and POSIX tools.
. "$(dirname -- "$0")/../lib/common.sh"
problems=
add() { problems="$problems
- $1"; }

case $(uname -s) in
  Darwin | Linux) ;;
  *) add "this system is $(uname -s); Blueprint runs on macOS and Linux only." ;;
esac
command -v uv >/dev/null 2>&1 ||
  add "uv is not installed, so the blueprint command cannot run: install it from https://docs.astral.sh/uv/."
command -v git >/dev/null 2>&1 ||
  add "git is not installed, so a repository's pinned Blueprint release cannot be fetched, nor a newer one found: install it."

[ -n "$problems" ] || exit 0
text=$(json "Blueprint: some of what it needs is missing.$problems")
printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s The user was shown this note when the session started; help them fix it before work that needs the blueprint command."}}\n' \
  "$text" "$text"
exit 0
