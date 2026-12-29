from enum import StrEnum
from pathlib import Path

from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError


class Guide(StrEnum):
    # Each is a file beside this one, and the text behind the plugin's skill of that name.
    BADGES = "badges"
    RECORDS = "records"
    SYNC = "sync"
    VERIFY = "verify"


SHOW = Usage(f"blueprint guide show <{'|'.join(Guide)}>", positional="name")


def show(args: list[str]) -> dict[str, object]:
    name = parse(args, SHOW).positional
    if name not in Guide:
        raise RefusalError(
            ErrorCode.INVALID_INPUT, f"There is no guide named {name!r}.", f"Name one of: {', '.join(Guide)}."
        )
    return {"text": Path(__file__).with_name(f"{name}.md").read_text(encoding="utf-8")}


COMMANDS = [Command("guide", "show", "Return how to do a piece of work with Blueprint, as this release does it.", show)]
