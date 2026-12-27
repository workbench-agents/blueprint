import os

from blueprint.cli.args import Usage, parse
from blueprint.cli.command import Command
from blueprint.cli.reply import ErrorCode, RefusalError
from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.status.commands import version

SETUP = Usage("blueprint repo setup")


def setup(args: list[str]) -> dict[str, object]:
    parse(args, SETUP)
    own = version()
    path = repo.repo_root() / pin.PIN_FILE
    with repo.file_errors_refused():
        pinned = pin.read(path)
        if pinned is None:
            text = pin.with_pin(pin.text_of(path), own)
            temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            try:
                temporary.write_bytes(text.encode("utf-8"))
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
            return {"file": str(path), "version": own, "written": True}
    if pinned != own:
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"This repository pins Blueprint {pinned} in {path}, and this is Blueprint {own}.",
            f'Leave the pin as it is. A move to {own} is a change of its own: set version = "{own}" in that file '
            "[blueprint] table in a PR of its own, as the repository's rules say.",
        )
    return {"file": str(path), "version": own, "written": False}


COMMANDS = [
    Command(
        "repo",
        "setup",
        "Pin this repository to the Blueprint release that runs the command, in .workbench.toml.",
        setup,
    ),
]
