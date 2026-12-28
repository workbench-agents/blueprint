import json
import os
from pathlib import Path

from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError

PLUGIN_MANIFEST = Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json"
# A release run as a package, for a repository that pins it (bin/blueprint), has no manifest beside it: the launcher
# names the release it runs in this variable.
RELEASE_VARIABLE = "BLUEPRINT_VERSION"

SHOW = Usage("blueprint status show")


def version() -> str:
    if PLUGIN_MANIFEST.is_file():
        return json.loads(PLUGIN_MANIFEST.read_text())["version"]
    named = os.environ.get(RELEASE_VARIABLE)
    if named:
        return named
    raise RefusalError(
        ErrorCode.ENVIRONMENT,
        f"This Blueprint CLI does not know its release: no plugin manifest is beside it, and {RELEASE_VARIABLE} is "
        "not set.",
        "Run it through the plugin's blueprint command, which names the release it runs.",
    )


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    return {"version": version()}


COMMANDS = [Command("status", "show", "Show what can be done now.", show)]
