#!/bin/sh
# Claude Code runs this at the start of a session. In a repository pinned behind the newest Blueprint release, it
# shows the user one line and tells Claude how the repository moves to that release; in one whose pin is still in
# .blueprint.toml, which Blueprint no longer reads, it says so and how the pin moves to .workbench.toml; anywhere else, and when it
# cannot tell, it says nothing. It never fails the session: every exit is 0. Like every hook it needs only the shell
# and POSIX tools, and git, which it asks for the newest release at most once a day.
SOURCE_URL=https://github.com/workbench-agents/blueprint
case ${XDG_CACHE_HOME-} in
  /*) cache=$XDG_CACHE_HOME/blueprint ;;
  *) cache=${HOME:-/tmp}/.cache/blueprint ;;
esac

# The start of the awk programs below: passes over comments and the inside of multi-line strings, where a line that
# looks like a header is not one.
SKIP='
  !quoted && /^[ \t]*#/ { next }
  { was = quoted; if (gsub(/"""|\047\047\047/, "&") % 2) quoted = !quoted; if (was) next }'

# The pin, read as the launcher reads it: the [blueprint] table of .workbench.toml at the root of the git repository
# the session is in, the first folder up that holds .git.
root=$(pwd -P 2>/dev/null) || exit 0
while [ ! -e "$root/.git" ]; do
  [ "$root" = / ] && exit 0
  root=$(dirname -- "$root")
done
[ -f "$root/.workbench.toml" ] && [ ! -r "$root/.workbench.toml" ] && exit 0  # the command names it
text=$({ tr -d '\r' <"$root/.workbench.toml"; } 2>/dev/null) || text=
pin=$(printf '%s\n' "$text" | awk "$SKIP"'
  /^[ \t]*\[/ { inside = ($0 ~ /^[ \t]*\[[ \t]*["\047]?blueprint["\047]?[ \t]*\][ \t]*(#.*)?$/); next }
  inside && /^[ \t]*version[ \t]*=/ {
    if (match($0, /["\047][0-9]+\.[0-9]+\.[0-9]+["\047]/)) { print substr($0, RSTART + 1, RLENGTH - 2); exit }
  }')

# Into JSON: escape backslashes, quotes and tabs, and join the lines with \n.
json() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s/	/\\t/g' | awk 'NR > 1 { printf "\\n" } { printf "%s", $0 }'; }
tell() {
  printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s"}}\n' \
    "$(json "$1")" "$(json "$2")"
  exit 0
}

if [ -f "$root/.blueprint.toml" ] && ! printf '%s\n' "$text" | awk "$SKIP"'
  /^[ \t]*\[[ \t]*["\047]?blueprint["\047]?[ \t]*[].]/ { found = 1; exit }
  END { exit !found }'; then
  message="Blueprint: this repository's pin is in .blueprint.toml, which Blueprint no longer reads: ask Claude to move it to .workbench.toml, in a PR of its own."
  tell "$message" "$message
The user was shown this note when the session started. Until the pin moves, the blueprint command runs the installed plugin's release here, whatever .blueprint.toml says. If the repository's main branch has .workbench.toml already, bring it in. If not, when to move is the user's to decide: tell them once, where it fits, and do not start the move unasked. When they say to move: delete .blueprint.toml and run blueprint repo setup, which adds the section [blueprint] to .workbench.toml, the file the workbench's tools share, with the release that runs it; then run blueprint record validate."
fi
[ -n "$pin" ] && command -v git >/dev/null 2>&1 || exit 0

# The newest release, from the tags of Blueprint's repository: git, not the GitHub API, so it spends no API budget.
# Asked at most once a day, failed or not, and given 5 seconds, so a slow or missing network never holds the
# session; a failed ask keeps the version cached before it. The ask is a file in the cache, so a killed git leaves
# no pipe open.
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -t . -k 1,1n -k 2,2n -k 3,3n | tail -n 1)" = "$2" ]; }
if [ -z "$(find "$cache/latest" -mtime -1 2>/dev/null)" ] && mkdir -p "$cache" 2>/dev/null && [ -w "$cache" ]; then
  asked=$cache/latest.$$
  newest=
  {  # 2>/dev/null: a shell reports the timer it killed
    GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -oBatchMode=yes' git ls-remote --tags "$SOURCE_URL" 'blueprint--v*' >"$asked" 2>/dev/null </dev/null &
    ask=$!
    (sleep 5 && kill "$ask") >/dev/null 2>&1 &
    timer=$!
    wait "$ask" && newest=$(sed -n 's|.*refs/tags/blueprint--v\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$|\1|p' "$asked" |
      sort -t . -k 1,1n -k 2,2n -k 3,3n | tail -n 1) || newest=
    kill "$timer"
    wait "$timer"
  } 2>/dev/null
  rm -f "$asked"
  # A write that fails is let be (a file the user cannot write): touch, not a redirection on ':', whose failure
  # would end the shell. A folder that cannot be written is never asked from, so it cannot ask every session.
  if [ -n "$newest" ]; then
    { printf '%s\n' "$newest" >"$cache/latest"; } 2>/dev/null
  else
    { touch "$cache/latest"; } 2>/dev/null
  fi
fi
latest=$(head -n 1 "$cache/latest" 2>/dev/null | sed -n '/^[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*$/p')
[ -n "$latest" ] && newer "$pin" "$latest" || exit 0

message="Blueprint: $latest is out, and this repository pins $pin: ask Claude to move it to $latest, in a PR of its own."
context="$message
The user was shown this note when the session started. The blueprint command runs the release the repository pins in .workbench.toml, so moving to $latest changes what checks and writes its records, and when is the user's to decide: tell them once, where it fits, and do not set aside the task this session was started for, nor start the move unasked. When they say to move, that covers the issue, the commit, the push and the PR below, each made as the repository's own rules say:
1. File an issue for the move if the repository's rules want one, and work on a branch of its own.
2. In .workbench.toml, set version = \"$latest\" in the [blueprint] table.
3. Run blueprint record validate, and fix what it finds through the blueprint command, never by editing the records' files.
4. Read the release notes ($SOURCE_URL/releases/tag/blueprint--v$latest) and tell the user what the new release changes.
5. Commit it as a change that says the repository runs on Blueprint $latest, push, and open its PR."
tell "$message" "$context"
