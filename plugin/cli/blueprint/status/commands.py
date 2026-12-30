from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.status.release import version

SHOW = Usage("blueprint status show")


def show(args: list[str]) -> dict[str, object]:
    parse(args, SHOW)
    return {"version": version()}


COMMANDS = [Command("status", "show", "Show what can be done now.", show)]
