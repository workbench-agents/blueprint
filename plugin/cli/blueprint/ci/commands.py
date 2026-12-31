from pathlib import Path

from blueprint.repo import workflow
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command

SETUP = Usage("blueprint ci setup")
TEMPLATE = Path(__file__).with_name("workflow.yml")


def setup(args: list[str]) -> dict[str, object]:
    parse(args, SETUP)
    return workflow.write(repo.repo_root(), "blueprint-records.yml", TEMPLATE)


COMMANDS = [
    Command(
        "ci",
        "setup",
        "Write the GitHub workflow that fails a pull request when a record is invalid or a unit is stale.",
        setup,
    ),
]
