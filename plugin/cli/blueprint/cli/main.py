import sys
from dataclasses import replace

from blueprint.cli import crash
from blueprint.cli.index import COMMANDS, every_action, next_actions
from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, Failure, Ok, Partial, RefusalError, Reply, to_json

BUG_FORM = "https://github.com/workbench-agents/blueprint/issues/new?template=bug.yml"


def dispatch(argv: list[str]) -> Ok | Partial:
    # A command is its first two words, matched exactly; the arguments after them go to the command's parser.
    command = COMMANDS.get((argv[0], argv[1])) if len(argv) >= 2 else None
    if command is None:
        given = " ".join(argv[:2])
        raise RefusalError(
            ErrorCode.UNKNOWN_COMMAND,
            f"There is no command named {given!r}." if argv else "No command was given.",
            f"Run one of: {', '.join(command.spelling for command in COMMANDS.values())}.",
        )
    refuse_bad_settings()
    answer = command.run(argv[2:])
    if isinstance(answer, Partial):
        return replace(answer, next=next_actions(command))
    return Ok(answer, next_actions(command))


def refuse_bad_settings() -> None:
    # A settings file that cannot be read stops every command, as it does the workbench's other tools. A command that
    # needs no repository runs outside one too.
    try:
        root = repo.repo_root()
    except RefusalError:
        return
    with repo.file_errors_refused():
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
        unknown = refusal.code is ErrorCode.UNKNOWN_COMMAND
        actions = every_action() if unknown else next_actions(COMMANDS[argv[0], argv[1]])
        reply = Failure(refusal.code, refusal.message, refusal.hint, actions)
        text = to_json(reply)
    except Exception as exc:  # the one guard that keeps any crash inside the reply envelope
        reply = internal_error(exc, argv)
        text = to_json(reply)
    sys.stdout.write(text + "\n")
    # A partial reply is one the caller can use, so it does not stop a chain of commands.
    return 1 if isinstance(reply, Failure) else 0


def run() -> None:
    # The entry point of the package a pinned release is installed as (pyproject.toml); run.py does the same.
    sys.exit(main(sys.argv[1:]))
