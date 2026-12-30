import os
from pathlib import Path

from blueprint.shared.reply import ErrorCode, RefusalError

RECORDS_FOLDER = "blueprint"
# What makes a folder a record.
RECORD_FILE = "record.json"
TREE_INIT = "blueprint tree init"


def records(root: Path) -> dict[str, list[Path]]:
    # The one walk of the tree, done on every command: nothing is stored that a `git mv` could leave stale.
    found: dict[str, list[Path]] = {}
    for folder in records_under(root / RECORDS_FOLDER):
        found.setdefault(folder.name, []).append(folder)
    return {name: sorted(found[name]) for name in sorted(found)}


def records_under(top: Path) -> list[Path]:
    # Every record in the folders beneath top, at any depth; top itself is not one of them.
    if not top.is_dir():
        return []
    found: list[Path] = []
    pending = [top]
    while pending:
        with os.scandir(pending.pop()) as entries:
            # A symlinked folder could lead back up the tree; a dot-folder is never a short name.
            folders = [
                Path(entry.path)
                for entry in entries
                if not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False)
            ]
        for folder in folders:
            if (folder / RECORD_FILE).is_file():
                found.append(folder)
            pending.append(folder)
    return sorted(found)


def tops(root: Path) -> list[Path]:
    # The top record, or the records nearest to the records folder when some are misplaced.
    folders = records_under(root / RECORDS_FOLDER)
    depth = min((len(folder.parts) for folder in folders), default=0)
    return [folder for folder in folders if len(folder.parts) == depth]


def find(root: Path, short_name: str) -> Path:
    found = records(root)
    folders = found.get(short_name, [])
    if not folders:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"There is no record named {short_name!r} in {root / RECORDS_FOLDER}.",
            f"Records here: {', '.join(found)}. `blueprint record create --under <short_name>` makes one."
            if found
            else f"Records here: none yet. `{TREE_INIT}` creates the top record of the tree.",
        )
    if len(folders) > 1:
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"{len(folders)} records are named {short_name!r}: {', '.join(str(folder) for folder in folders)}.",
            "Tell the user that a short name is unique in the repository: all but one of these folders have to "
            f"be renamed by hand, each with short_name in its {RECORD_FILE}.",
        )
    return folders[0]


def by_name(root: Path) -> dict[str, Path]:
    # Every record, or the refusal of a name two of them share, as a unit's name would then be ambiguous.
    return {
        short_name: find(root, short_name) if len(folders) > 1 else folders[0]
        for short_name, folders in records(root).items()
    }
