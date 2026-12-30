import sys

from blueprint.cli import crash
from blueprint.cli.index import COMMANDS, STATUS_SHOW, next_actions
from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.shared.args import UsageAskedError
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, Failure, NextAction, Ok, RefusalError, Reply, to_json
from blueprint.status.commands import version

BUG_FORM = "https://github.com/workbench-agents/blueprint/issues/new?template=bug.yml"


def command_of(argv: list[str]) -> Command | None:
    # A command is its first two words, matched exactly; the arguments after them go to the command's parser.
    return COMMANDS.get((argv[0], argv[1])) if len(argv) >= 2 else None


def usage_of(command: Command) -> str:
    # A command's usage is held by its parser, which every command calls before it does anything.
    try:
        command.run(["--help"])
    except UsageAskedError as asked:
        return str(asked)
    msg = f"{command.spelling} did not parse its arguments"
    raise TypeError(msg)


def help_on(words: list[str]) -> Ok | None:
    # The commands whose first words, the noun and the verb, are these; with no words, all of them.
    listed = [command for command in COMMANDS.values() if [command.noun, command.verb][: len(words)] == words]
    if not listed:
        return None
    fields: dict[str, object] = {"version": version(), "commands": [usage_of(command) for command in listed]}
    return Ok(fields, [NextAction(STATUS_SHOW.spelling, STATUS_SHOW.about)])


def dispatch(argv: list[str]) -> Ok:
    if (not argv or argv[-1] == "--help") and (reply := help_on(argv[:-1][:2])):
        return reply
    command = command_of(argv)
    if command is None:
        given = " ".join(argv[:2])
        raise RefusalError(
            ErrorCode.UNKNOWN_COMMAND,
            f"There is no command named {given!r}.",
            f"Run one of: {', '.join(command.spelling for command in COMMANDS.values())}.",
        )
    # Around every command, so none has to turn an error of a file into a refusal itself.
    with repo.file_errors_refused():
        refuse_bad_settings()
        return Ok(command.run(argv[2:]), next_actions(command))


def refuse_bad_settings() -> None:
    # A settings file that cannot be read stops every command, as it does the workbench's other tools. A command that
    # needs no repository runs outside one too.
    try:
        root = repo.repo_root()
    except RefusalError:
        return
    pin.read(root / pin.PIN_FILE)


def internal_error(exc: Exception, argv: list[str]) -> Failure:
    saved = crash.save(exc, argv)
    report = (
        f"Put in it the text of the report saved in {saved}, which holds nothing of the user's project, and not this "
        "reply, which names a folder of theirs."
        if saved
        else "The details could not be saved to a file, so name the command that failed."
    )
    return Failure(
        ErrorCode.INTERNAL,
        "Blueprint failed with an internal error; this is a bug in Blueprint, not in the input.",
        f"Tell the user that Blueprint hit a bug, and offer to file it as a public issue with the form {BUG_FORM}. "
        f"File it only if they agree. {report} Add nothing else from the project unless they agree to that too. "
        "Do not retry the same command.",
        [],
    )


def main(argv: list[str]) -> int:
    try:
        reply: Reply = dispatch(argv)
        # Inside the guard: fields that cannot be written as a JSON reply are a crash like any other.
        text = to_json(reply)
    except KeyboardInterrupt:
        return 130  # no reply and no traceback; the launcher reports the missing reply
    except RefusalError as refusal:
        reply = Failure(refusal.code, refusal.message, refusal.hint, next_actions(command_of(argv)))
        text = to_json(reply)
    except Exception as exc:  # the one guard that keeps any crash inside the reply envelope
        reply = internal_error(exc, argv)
        text = to_json(reply)
    sys.stdout.write(text + "\n")
    return 1 if isinstance(reply, Failure) else 0


def run() -> None:
    # The entry point of the package a pinned release is installed as (pyproject.toml); run.py does the same.
    sys.exit(main(sys.argv[1:]))
