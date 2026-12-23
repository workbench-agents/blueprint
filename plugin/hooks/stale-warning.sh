#!/bin/sh
# Claude Code runs this after each git command of the agent's, a failed one too, as its commit may have landed before
# the rest failed: its one argument names the event, PostToolUse or PostToolUseFailure, as the reply must. After a commit or a push in a repository that holds
# Blueprint records, it runs the stale check and names the stale units to Claude; it blocks nothing. It is the one
# hook that needs more than the shell, POSIX tools and git: the blueprint command, which runs with uv. When that
# gives no answer (no uv, a pinned release without the check), it says nothing.
# After the command, not before it: Claude reads the note with the command's result either way, and only then does
# the check see what the whole command changed.

# The command, from the JSON on standard input: its first "command", which is the tool's input.
command=$(grep -oE '"command": *"([^"\\]|\\.)*"' | head -n 1 |
  sed -E 's/^"command": *"//; s/"$//; s/\\n/;/g; s/\\t/ /g; s/\\(.)/\1/g')
folder="('[^']*'|\"[^\"]*\"|[^ ;&|]+)"
git=$(printf '%s\n' "$command" |
  grep -oE "(^|[^[:alnum:]_.-])git( +(-[cC] +$folder|--[a-z-]+(=$folder)?))* +(commit|push)([^[:alnum:]_-]|\$)" | head -n 1)
[ -n "$git" ] || exit 0

# The folder the command worked in: the one git -C names, else the one it began by entering, else the session's. A
# worktree is often reached that way, and its units are the ones that count. Claude Code may have followed the cd
# already; a folder that cannot be entered otherwise, such as one named by a variable, is not guessed at.
there=$(printf '%s\n' "$git" | sed -nE "s/.* -C +$folder.*/\1/p")
[ -n "$there" ] || there=$(printf '%s\n' "$command" | sed -nE "s/^ *cd +$folder *(;|&&).*/\1/p" | head -n 1)
there=$(printf '%s\n' "$there" | sed -E "s/^(['\"])(.*)['\"]\$/\2/")
case $there in "~/"*) there=$HOME/${there#"~/"} ;; esac
if [ -n "$there" ] && ! CDPATH= cd -- "$there" >/dev/null 2>&1; then
  case $(pwd 2>/dev/null)/ in */"${there%/}"/) ;; *) exit 0 ;; esac
fi

root=$(pwd -P 2>/dev/null) || exit 0
while [ ! -e "$root/.git" ]; do
  [ -z "$root" ] && exit 0
  root=${root%/*}
done
[ -n "$(find "$root/blueprint" -name record.json -type f 2>/dev/null | head -n 1)" ] || exit 0

# Each stale unit opens with its name and its state; a unit it cites, with its name and a revision.
stale=$(cd "$root" && "$(dirname -- "$0")/../bin/blueprint" links check 2>/dev/null </dev/null |
  grep -oE '\{"unit": "[^"]*", "state": "' | cut -d '"' -f 4)
[ -n "$stale" ] || exit 0

count=$(printf '%s\n' "$stale" | wc -l | tr -d ' ')
names=$(printf '%s\n' "$stale" | head -n 20 | awk 'NR > 1 { printf ", " } { printf "%s", $0 }')
[ "$count" -le 20 ] || names="$names and $((count - 20)) more"
context="Blueprint: stale units in $root: $names. Their code, tests or wording, or a unit they cite, changed since they were linked. Nothing is blocked, and a branch may collect more commits first, but no unit should be stale when its pull request merges. blueprint links check names the lines. A unit that still holds is linked again with blueprint unit link; one that no longer does is raised with the user."
# Into JSON: escape backslashes, quotes and tabs, which a path may hold.
printf '{"hookSpecificOutput": {"hookEventName": "%s", "additionalContext": "%s"}}\n' "${1:-PostToolUse}" \
  "$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g; s/	/\\t/g')"
exit 0
