#!/bin/sh
# Claude Code runs this before Claude reads, edits or writes a file, with the argument PreToolUse, and when a session
# starts or is compacted, with SessionStart. Before a file is touched, it shows Claude the units linked to its code,
# each once; it blocks nothing. Claude gets the text with the tool's result, so the read is what brings it before an
# edit. It runs the blueprint command, as only the CLI reads records; when that gives no answer (no uv, a pinned
# release without the command, a damaged file), it says nothing.
. "$(dirname -- "$0")/../lib/pin.sh"
. "$(dirname -- "$0")/../lib/common.sh"

event=$(cat)
# field <name>: a field of the event as it is written in the JSON, still escaped. A name inside a text is \"name\".
field() { printf '%s\n' "$event" | grep -oE "\"$1\": *\"([^\"\\\\]|\\\\.)*\"" | head -n 1 | sed -E 's/^"[a-z_]*": *"//; s/"$//'; }

session=$(field session_id)
case $session in '' | *[!A-Za-z0-9_-]*) exit 0 ;; esac
agent=$(field agent_id)
case $agent in *[!A-Za-z0-9_-]*) exit 0 ;; esac
# What was shown, in a file for each session and for each subagent, which starts with an empty context: a line for each
# file asked about, by its full path, and for each unit, by its name.
shown=$(cache_dir blueprint)/shown

if [ "${1:-PreToolUse}" = SessionStart ]; then
  # A compaction drops what was shown. The files of sessions long gone go too.
  rm -f "$shown/$session."
  find "$shown" -type f -mtime +7 -exec rm -f {} + 2>/dev/null
  exit 0
fi

file=$(field file_path | sed 's/\\\(["\\/]\)/\1/g')
[ -n "$file" ] || exit 0
# From the file, not from the session's folder: agents often work in a worktree the session is not in.
CDPATH= cd -- "$(dirname -- "$file")" 2>/dev/null && root=$(repo_root) || exit 0
path=$(pwd -P)/$(basename -- "$file")
path=${path#"$root"/}
folder=$shown
shown=$shown/$session.$agent
! grep -qxF -- "$root/$path" "$shown" 2>/dev/null || exit 0

# Most files have no unit, and the command takes half a second: it runs only when a links file names this one. A path
# that is not plain ASCII is written escaped there, so the command is asked.
[ -n "$(printf '%s' "$path" | LC_ALL=C tr -d ' -~')" ] || [ -n "$(find "$root/blueprint" -path '*/.links/*' -type f -exec grep -lF "\"file\": \"$(json "$path")\"" {} + 2>/dev/null | head -n 1)" ] || exit 0

reply=$(cd "$root" && "$(dirname -- "$0")/../bin/blueprint" links show "$path" 2>/dev/null </dev/null)
case $reply in '{"status": "ok"'*) ;; *) exit 0 ;; esac
mkdir -p "$folder" 2>/dev/null
{ printf '%s\n' "$root/$path" >>"$shown"; } 2>/dev/null

# Each unit of the reply on a line: its name, its title and its statement, a tab between them. The texts are still
# escaped, as they go into the hook's own JSON.
text='"(([^"\\]|\\.)*)"'
units=$(printf '%s\n' "$reply" |
  grep -oE "\{\"unit\": $text, \"title\": $text, \"statement\": $text\}" |
  sed -E "s/^\{\"unit\": $text, \"title\": $text, \"statement\": $text\}\$/\1	\3	\5/")
[ -n "$units" ] || exit 0

[ ! -f "$shown" ] || units=$(printf '%s\n' "$units" | awk 'new { if (!($1 in had)) print; next } { had[$1] }' "$shown" new=1 -)
[ -n "$units" ] || exit 0
{ printf '%s\n' "$units" | cut -f 1 >>"$shown"; } 2>/dev/null

# Claude Code shows Claude only the start of a text over 10,000 characters: past 8,000, a unit is its title alone.
context="Blueprint: the code in $path carries out these units of the repository's design records, its decisions (D) and constraints (C). An edit that goes against one changes the design. Change a small decision yourself, revise its unit in the same pull request and name it in your report. Before you go against one that matters, ask the user, or as a subagent stop and report it: a constraint, a decision that other work builds on or that is costly to change back, or one whose reason says that the user made it. blueprint record show <record> --unit <number> gives a unit's reason; a unit's name is its record and its number."
printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "%s%s"}}\n' "$(json "$context")" \
  "$(printf '%s\n' "$units" | awk -F '\t' '{ size += length; printf "\\n- %s %s.%s", $1, $2, (size > 8000 ? "" : " " $3) }')"
exit 0
