from pathlib import Path

from blueprint.shared.reply import ErrorCode, RefusalError

# Only `record validate` returns what a damaged file holds. A command that needs one is refused and points there.


def refuse_damaged(root: Path, damaged: dict[str, list[Path]]) -> None:
    # damaged holds, for each record by its short name, the files that cannot be used.
    if any(damaged.values()):
        raise refusal(root, damaged)


def refusal(root: Path, damaged: dict[str, list[Path]]) -> RefusalError:
    named = {short_name: paths for short_name, paths in damaged.items() if paths}
    files = [path.relative_to(root).as_posix() for paths in named.values() for path in paths]
    commands = [f"`blueprint record validate {short_name}`" for short_name in named]
    return RefusalError(
        ErrorCode.NOT_ALLOWED_NOW,
        f"Nothing was done. Damaged files, which cannot be used as written: {', '.join(files)}.",
        f"Repair them first: {', '.join(commands)} returns what each one holds and how it is repaired. Then run "
        "this command again.",
    )
