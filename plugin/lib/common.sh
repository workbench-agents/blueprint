# What the plugin's hooks and its launcher share, beside how they read the pin (pin.sh); sourced by them, never run.

# json <text>: the text as it goes between the quotes of a JSON string: backslashes, quotes and tabs escaped, lines
# joined with \n, and a ? for any other control character, as a path may hold any. A byte that is not UTF-8 is left out,
# as JSON holds none; without iconv the text passes as it is.
json() { printf '%s' "$1" | { iconv -c -f UTF-8 -t UTF-8 || cat; } 2>/dev/null | sed 's/\\/\\\\/g; s/"/\\"/g; s/	/\\t/g; s/[[:cntrl:]]/?/g' | awk 'NR > 1 { printf "\\n" } { printf "%s", $0 }'; }

# repo_root: the root of the git repository the current folder is in, the first folder up that holds .git, as the CLI
# finds it. Outside a repository it prints nothing and fails.
repo_root() (
  folder=$(pwd -P 2>/dev/null) || exit 1
  while [ ! -e "$folder/.git" ]; do
    [ -n "$folder" ] || exit 1
    folder=${folder%/*}
  done
  printf '%s\n' "${folder:-/}"
)

# holds_records <root>: whether the repository holds a record, a folder with a record.json, anywhere beneath blueprint/.
holds_records() { [ -n "$(find "$1/blueprint" -name record.json -type f 2>/dev/null | head -n 1)" ]; }

# own_version <plugin>: the version in the manifest of the plugin in that folder, its one home; nothing when it has none.
# It reads the manifest as it is laid out here, a name on each line.
own_version() {
  sed -n 's/^ *"version": *"\([0-9A-Za-z.+-]*\)".*/\1/p' "$1/.claude-plugin/plugin.json" 2>/dev/null | head -n 1
}
