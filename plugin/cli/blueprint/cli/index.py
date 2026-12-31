from blueprint.badge.commands import COMMANDS as BADGE
from blueprint.ci.commands import COMMANDS as CI
from blueprint.coverage.commands import COMMANDS as COVERAGE
from blueprint.guide.commands import COMMANDS as GUIDE
from blueprint.links.commands import COMMANDS as LINKS
from blueprint.outline.commands import COMMANDS as OUTLINE
from blueprint.record.commands import COMMANDS as RECORD
from blueprint.repo.commands import COMMANDS as REPO
from blueprint.shared.command import Command
from blueprint.shared.reply import NextAction
from blueprint.status.commands import COMMANDS as STATUS
from blueprint.sync.commands import COMMANDS as SYNC
from blueprint.tree.commands import COMMANDS as TREE
from blueprint.unit.commands import COMMANDS as UNIT
from blueprint.verify.commands import COMMANDS as VERIFY

COMMANDS: dict[tuple[str, str], Command] = {
    (command.noun, command.verb): command
    for command in (
        *STATUS,
        *GUIDE,
        *REPO,
        *TREE,
        *RECORD,
        *UNIT,
        *OUTLINE,
        *LINKS,
        *SYNC,
        *VERIFY,
        *COVERAGE,
        *BADGE,
        *CI,
    )
}


STATUS_SHOW = COMMANDS["status", "show"]


def next_actions(command: Command | None) -> list[NextAction]:
    # The list of commands is in the replies of `status show` and to a command there is none of (None) alone
    # (reply:D002): an agent makes many calls, and reads every reply in full.
    listed = COMMANDS.values() if command in {None, STATUS_SHOW} else [STATUS_SHOW]
    return [NextAction(found.spelling, found.about) for found in listed]
