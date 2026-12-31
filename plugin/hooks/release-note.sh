#!/bin/sh
# Claude Code runs this at the start of a session. In a repository pinned behind the newest Blueprint release, it
# shows the user one line and tells Claude how the repository moves to that release; anywhere else, and when it cannot
# tell, it says nothing. It never fails the session: every exit is 0. Like every hook it needs only the shell
# and POSIX tools, and git, which it asks for the newest release at most once a day.
SOURCE_URL=https://github.com/workbench-agents/blueprint
. "$(dirname -- "$0")/../lib/pin.sh"
. "$(dirname -- "$0")/../lib/common.sh"
cache=$(cache_dir blueprint)

# The pin, read as the launcher reads it: the [blueprint] table of .workbench.toml at the root of the git repository
# the session is in.
root=$(repo_root) || exit 0
[ -r "$root/$SETTINGS" ] || exit 0  # the command names one that cannot be read
pin=$(pin_of blueprint <"$root/$SETTINGS")

tell() {
  printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s"}}\n' \
    "$(json "$1")" "$(json "$2")"
  exit 0
}

[ -n "$pin" ] && command -v git >/dev/null 2>&1 || exit 0

# The newest release, from the tags of Blueprint's repository: git, not the GitHub API, so it spends no API budget.
# Asked at most once a day, failed or not, and given 5 seconds, so a slow or missing network never holds the
# session; a failed ask keeps the version cached before it. The ask is a file in the cache, so a killed git leaves
# no pipe open.
if [ -z "$(find "$cache/latest" -mtime -1 2>/dev/null)" ] && mkdir -p "$cache" 2>/dev/null && [ -w "$cache" ] &&
  { [ ! -e "$cache/latest" ] || [ -w "$cache/latest" ]; }; then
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
  # A write that fails is let be (a full disk): touch, not a redirection on ':', whose failure would end the shell.
  # A folder or an answer that cannot be written is never asked from, so it cannot ask every session.
  if [ -n "$newest" ]; then
    { printf '%s\n' "$newest" >"$cache/latest"; } 2>/dev/null
  else
    { touch "$cache/latest"; } 2>/dev/null
  fi
fi
latest=$(head -n 1 "$cache/latest" 2>/dev/null | sed -n '/^[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*$/p')
[ -n "$latest" ] && older "$pin" "$latest" || exit 0

message="Blueprint: $latest is out, and this repository pins $pin: ask Claude to move it to $latest, in a PR of its own."
context="$message
The user was shown this note when the session started. The blueprint command runs the release the repository pins in .workbench.toml, so moving to $latest changes what checks and writes its records, and when is the user's to decide: tell them once, where it fits, and do not set aside the task this session was started for, nor start the move unasked. When they say to move, that covers the issue, the commit, the push and the PR below, each made as the repository's own rules say:
1. File an issue for the move if the repository's rules want one, and work on a branch of its own.
2. In .workbench.toml, set version = \"$latest\" in the [blueprint] table.
3. Run blueprint record validate, and fix what it finds through the blueprint command, never by editing the records' files.
4. If the repository has .github/workflows/blueprint-badges.yml, run blueprint badge setup, which brings it up to date. If it has not and is on GitHub, ask the user once whether its README should show Blueprint's badges; on a yes, do what the skill blueprint:badges says in a PR of its own, after this one.
5. If the repository has .github/workflows/blueprint-records.yml, run blueprint ci setup, which brings it up to date.
6. Read the release notes ($SOURCE_URL/releases/tag/blueprint--v$latest) and tell the user what the new release changes.
7. Commit it as a change that says the repository runs on Blueprint $latest, push, and open its PR."
tell "$message" "$context"
