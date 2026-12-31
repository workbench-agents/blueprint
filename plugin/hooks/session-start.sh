#!/bin/sh
# Claude Code runs this at the start of a session: it warns that this release of Blueprint is a work in progress, and says what can be tried (#196).
# It runs every session, so it needs only the shell and POSIX tools: no uv, no Python, no network.
# The version is read from the manifest on every run, so a release needs no edit here.
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$root/lib/common.sh"
version=$(own_version "$root")
release=${version:+Blueprint release $version}
release=${release:-a Blueprint release of unknown version}

warning="This is $release. It is a work in progress, not ready for real work. You can try recording decisions and linking them to code; a new version may break the records an earlier one wrote."
context="The plugin in this session is $release. It is a work in progress, not ready for real work. Recording decisions and linking them to code can be tried, with its skills and its blueprint command; no skill guides a design session yet, and a new version may break the records an earlier one wrote. The user was shown this warning when the session started."

printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s"}}\n' \
  "$warning" "$context"
