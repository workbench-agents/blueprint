#!/bin/sh
# Claude Code runs this after each git command of the agent's, a failed one too, as its commit may have landed before
# the rest failed: its one argument names the event, PostToolUse or PostToolUseFailure, as the reply must. After a commit or a push in a repository that holds
# Blueprint records, it runs the stale check and names the stale units to Claude; it blocks nothing. It
# needs more than the shell, POSIX tools and git: the blueprint command, which runs with uv. When that
# gives no answer (no uv, a pinned release without the check, a damaged file in a record), it says nothing.
# After the command, not before it: Claude reads the note with the command's result either way, and only then does
# the check see what the whole command changed.

. "$(dirname -- "$0")/../lib/common.sh"

# The command, from the JSON on standard input: its first "command", which is the tool's input.
command=$(grep -oE '"command": *"([^"\\]|\\.)*"' | head -n 1 |
  sed -E 's/^"command": *"//; s/"$//; s/\\n/;/g; s/\\t/ /g; s/\\(.)/\1/g')
# Only the plain forms are read, as no pattern can read all of the shell: git, then -C or -c with a value, --name or
# --name=value, then commit or push. A value may be quoted, whole or in part. Any other form is passed over.
folder="(('[^']*'|\"[^\"]*\"|[^ ;&|'\"])+)"
git=$(printf '%s\n' "$command" |
  grep -oE "(^|[^[:alnum:]_.-])git( +(-[cC] +$folder|--[a-z-]+(=$folder)?))* +(commit|push)([^[:alnum:]_-]|\$)" | head -n 1)
[ -n "$git" ] || exit 0

# The folder the command worked in: the one it began by entering, else the session's, and from there the one each git -C
# names in turn. A worktree is often reached that way, and its units are the ones that count. Claude Code may have
# followed the cd already, never a -C; a folder that cannot be entered otherwise, such as one named by a variable, is
# not guessed at, unless a full path comes after it.
lost=
session=$(pwd 2>/dev/null)/
while IFS= read -r there; do
  # The first line is the cd's, empty when there is none: only it is held against the session's folder.
  followed=$session session=
  there=$(printf '%s\n' "$there" | sed -E "s/^(['\"])(.*)['\"]\$/\2/")
  case $there in "~/"*) there=$HOME/${there#"~/"} ;; esac
  [ -n "$there" ] || continue
  if CDPATH= cd -- "$there" >/dev/null 2>&1; then
    case $there in /*) lost= ;; esac
  else
    case $followed in */"${there%/}"/) ;; *) lost=yes ;; esac
  fi
done <<EOF
$(printf '%s\n' "$command" | sed -nE "s/^ *cd +$folder.*/\1/p" | head -n 1)
$(printf '%s\n' "$git" | grep -oE " -C +$folder" | sed 's/^ -C *//')
EOF
[ -z "$lost" ] || exit 0

root=$(repo_root) && holds_records "$root" || exit 0

# Each stale unit opens with its name and its state; a unit it cites, with its name and whether it is gone.
stale=$(cd "$root" && "$(dirname -- "$0")/../bin/blueprint" links check 2>/dev/null </dev/null |
  grep -oE '\{"unit": "[^"]*", "state": "' | cut -d '"' -f 4)
[ -n "$stale" ] || exit 0

count=$(printf '%s\n' "$stale" | wc -l | tr -d ' ')
names=$(printf '%s\n' "$stale" | head -n 20 | awk 'NR > 1 { printf ", " } { printf "%s", $0 }')
[ "$count" -le 20 ] || names="$names and $((count - 20)) more"
context="Blueprint: stale units in $root: $names. Their code, tests or wording, or a unit they cite, changed since they were linked. Nothing is blocked, and a branch may collect more commits first, but no unit should be stale when its pull request merges. blueprint links check names the lines. Before the merge, run the skill blueprint:sync, which takes just these and judges whether each still holds. Do not link them again by hand with blueprint unit link: that judges nothing."
printf '{"hookSpecificOutput": {"hookEventName": "%s", "additionalContext": "%s"}}\n' "${1:-PostToolUse}" \
  "$(json "$context")"
exit 0
