from blueprint.links.commands import COMMANDS as LINKS
from blueprint.outline.commands import COMMANDS as OUTLINE
from blueprint.record.commands import COMMANDS as RECORD
from blueprint.repo.commands import COMMANDS as REPO
from blueprint.shared.command import Command
from blueprint.shared.reply import NextAction
from blueprint.status.commands import COMMANDS as STATUS
from blueprint.tree.commands import COMMANDS as TREE
from blueprint.unit.commands import COMMANDS as UNIT

COMMANDS: dict[tuple[str, str], Command] = {
    (command.noun, command.verb): command for command in (*STATUS, *REPO, *TREE, *RECORD, *UNIT, *OUTLINE, *LINKS)
}


STATUS_SHOW = COMMANDS["status", "show"]


def every_action() -> list[NextAction]:
    return [NextAction(command.spelling, command.about) for command in COMMANDS.values()]


def next_actions(command: Command) -> list[NextAction]:
    # The list of commands is in the reply of `status show` alone (reply:D002): an agent makes many calls, and reads
    # every reply in full.
    return every_action() if command is STATUS_SHOW else [NextAction(STATUS_SHOW.spelling, STATUS_SHOW.about)]
