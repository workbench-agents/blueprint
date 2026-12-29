import os
from collections import defaultdict
from pathlib import Path

from blueprint.links.model import LINKS_FOLDER
from blueprint.outline.store import OUTLINE_FILE
from blueprint.record import store
from blueprint.record.model import SYSTEM, RecordFile
from blueprint.record.validation import RECORD_FILES, UNIT_FILE, Issue, IssueKind
from blueprint.tree import store as tree
from blueprint.tree.store import RECORD_FILE, RECORDS_FOLDER

MOVE_OUT = f"Tell the user to move it out of {RECORDS_FOLDER}/ or remove it"
HOLDS = (
    f"a record's folder holds only {RECORD_FILE}, {OUTLINE_FILE}, its unit files, its {LINKS_FOLDER} folder and "
    "the folders of its records"
)


def entries(folder: Path) -> list[os.DirEntry[str]]:
    with os.scandir(folder) as found:
        return sorted(found, key=lambda entry: entry.name)


def is_record(path: Path) -> bool:
    return (path / RECORD_FILE).is_file()


def no_record_folder(entry: os.DirEntry[str]) -> Issue:
    return Issue(
        file=entry.name,
        kind=IssueKind.STRUCTURE,
        problem=f"The folder {entry.name} holds no {RECORD_FILE}, but every folder in the tree is a record.",
        fix=f"{MOVE_OUT}; a record in it is moved here as a folder of its own. "
        "`blueprint record create --under <short_name>` creates a record.",
    )


def stray_file(entry: os.DirEntry[str]) -> Issue:
    return Issue(
        file=entry.name,
        kind=IssueKind.STRUCTURE,
        problem=f"{entry.name} is no part of the record: {HOLDS}.",
        fix=f"When it is one of these under a wrong name, such as another case, tell the user to rename it with "
        f"`git mv`. Else: {MOVE_OUT}.",
    )


def belongs(entry: os.DirEntry[str]) -> bool:
    return entry.is_file() and (entry.name in RECORD_FILES or UNIT_FILE.fullmatch(entry.name) is not None)


def folder_issues(folder: Path) -> tuple[list[Issue], list[str]]:
    # The faults of what the folder holds, and the records it holds. A dot-name is skipped, as by the walk:
    # it is a temporary file of a write, or a file of the operating system.
    found: list[Issue] = []
    records: list[str] = []
    for entry in entries(folder):
        path = Path(entry.path)
        if entry.name.startswith("."):
            continue
        if entry.is_dir(follow_symlinks=False):
            if is_record(path):
                records.append(entry.name)
            else:
                found.append(no_record_folder(entry))
        elif not belongs(entry):
            found.append(stray_file(entry))
    return found, records


def not_a_system(short_name: str, records: list[str]) -> Issue:
    return Issue(
        file=RECORD_FILE,
        kind=IssueKind.STRUCTURE,
        problem=f"The record holds the records {', '.join(records)}, but it is not a {SYSTEM}, the only type "
        "that has parts.",
        fix=f"Tell the user to add {SYSTEM} to types in {RECORD_FILE}, or to move those records beneath a {SYSTEM} "
        f"record; `blueprint record show {short_name}` returns the record.",
    )


def beside_top(entry: os.DirEntry[str], top: Path) -> Issue:
    where = "holds" if Path(entry.path) in top.parents else "is beside"
    return Issue(
        kind=IssueKind.STRUCTURE,
        problem=f"{entry.path} {where} {top}, the top record's folder: {RECORDS_FOLDER}/ holds the top "
        "record's folder alone, and every other record is beneath it.",
        fix=f"{MOVE_OUT}; a record in it is moved beneath the top record as a folder of its own.",
    )


def duplicate(short_name: str, folders: list[Path]) -> Issue:
    return Issue(
        kind=IssueKind.STRUCTURE,
        problem=f"{len(folders)} records are named {short_name!r}: {', '.join(str(folder) for folder in folders)}; "
        "a short name is unique in the repository.",
        fix=f"Tell the user that all but one of these folders have to be renamed by hand, each with short_name in "
        f"its {RECORD_FILE}.",
    )


def tops(folders: list[Path]) -> list[Path]:
    # The record or records nearest to the records folder; a fault outside every record's folder is theirs.
    depth = min(len(folder.parts) for folder in folders)
    return [folder for folder in folders if len(folder.parts) == depth]


def structure_issues(root: Path) -> dict[Path, list[Issue]]:
    # The faults of the tree, each on the record whose folder holds it. Only what a folder holds directly is
    # looked at: what a reported folder holds is the user's to sort when they move it.
    named = tree.records(root)
    folders = sorted(folder for found in named.values() for folder in found)
    issues: dict[Path, list[Issue]] = defaultdict(list)
    if not folders:
        return issues
    for folder in folders:
        found, records = folder_issues(folder)
        issues[folder] += found
        if records:
            # A record file that cannot be read is an issue of its own, which names no type.
            record = store.read_record(folder)
            if isinstance(record, RecordFile) and SYSTEM not in record.types:
                issues[folder].append(not_a_system(folder.name, records))
    for top in tops(folders):
        issues[top] += [
            beside_top(entry, top)
            for entry in entries(root / RECORDS_FOLDER)
            if Path(entry.path) != top and not entry.name.startswith(".")
        ]
    for short_name, found in named.items():
        if len(found) > 1:
            for folder in found:
                issues[folder].append(duplicate(short_name, found))
    return issues
