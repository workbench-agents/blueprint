from pathlib import Path

from blueprint.record.loaded import Records
from blueprint.record.model import SCHEMA_VERSION, SYSTEM, NewRecord, RecordFile
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.tree import store as tree
from blueprint.tree.store import RECORD_FILE, RECORDS_FOLDER
from blueprint.unit.model import Kind

SCHEMA_COMMAND = "blueprint record schema"


def top_folder(root: Path) -> Path:
    # Only the top record is placed by its short name alone; every other one goes beneath a record.
    tops = tree.tops(root)
    if tops:
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"The tree already has its top record, in {', '.join(str(folder) for folder in tops)}.",
            "A tree has one top record. `blueprint record create --under <short_name>` creates a record beneath "
            "a system record in it.",
        )
    return root / RECORDS_FOLDER


def under_folder(root: Path, under: str) -> Path:
    record = Records(root).find(under)
    if SYSTEM not in record.record.types:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The record was not created. --under: {under!r} is not a record with the type {SYSTEM}.",
            f"Only a {SYSTEM} record holds other records. Name a {SYSTEM} record with --under.",
        )
    return record.folder


def create(root: Path, new: NewRecord, under: str | None) -> tuple[RecordFile, Path]:
    # under is None for the top record of the tree.
    record = RecordFile(
        **new.model_dump(),
        schema_version=SCHEMA_VERSION,
        next_number=dict.fromkeys(Kind, 1),
    )
    with repo.locked(root):
        folder = (top_folder(root) if under is None else under_folder(root, under)) / new.short_name
        taken = tree.records(root).get(new.short_name, [])
        # The walk skips a symlinked folder, and a filesystem that ignores case finds Auth/ for auth:
        # a record file already at the path is never written over.
        if not taken and (folder / RECORD_FILE).is_file():
            taken = [folder]
        if taken:
            raise RefusalError(
                ErrorCode.CONFLICT,
                f"A record named {new.short_name!r} already exists in {taken[0]}.",
                f"`blueprint record show {new.short_name}` returns it. A new record needs another short_name.",
            )
        folder.mkdir(parents=True, exist_ok=True)
        repo.write_json(folder / RECORD_FILE, record.model_dump(mode="json"))
    return record, folder


def created(root: Path, under: str | None) -> dict[str, object]:
    # What record create and tree init share: the record from standard input, written at its place.
    new = read_model(NewRecord, SCHEMA_COMMAND, "The record was not created.")
    record, folder = create(root, new, under)
    return {"record": record.model_dump(mode="json"), "folder": str(folder)}
