#!/bin/sh
# Claude Code runs this at the start of a session: it warns that this release of Blueprint is not usable yet (#196 removes it).
# It runs every session, so it needs only the shell and POSIX tools: no uv, no Python, no network.
# The version is read from the manifest on every run, so a release needs no edit here.
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$root/lib/common.sh"
version=$(own_version "$root")
release=${version:+Blueprint release $version}
release=${release:-a Blueprint release of unknown version}

warning="This is $release. It is under active development and not usable yet."
context="The plugin in this session is $release. It is under active development and not usable yet: its skills and its blueprint command are not ready for real work. The user was shown this warning when the session started."

printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s"}}\n' \
  "$warning" "$context"
