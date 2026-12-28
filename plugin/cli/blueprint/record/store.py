import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from blueprint.record.model import SCHEMA_VERSION, SHORT_NAME, SHORT_NAME_SHAPE, SYSTEM, NewRecord, RecordFile
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors
from blueprint.tree import store as tree
from blueprint.tree.store import RECORD_FILE, RECORDS_FOLDER
from blueprint.unit.model import Kind
from blueprint.unit.store import unit_numbers


def check_short_name(short_name: str) -> None:
    if not SHORT_NAME.fullmatch(short_name):
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{short_name!r} is not a record's short name.",
            f"A short name is {SHORT_NAME_SHAPE}.",
        )


@dataclass(frozen=True)
class Fault:
    code: ErrorCode
    problem: str
    fix: str

    def refusal(self) -> RefusalError:
        return RefusalError(self.code, self.problem, self.fix)


def counter_faults(record: RecordFile, ids: list[str], where: Path) -> list[Fault]:
    found = []
    for kind in Kind:
        highest = max((int(unit[1:]) for unit in ids if unit[0] == kind), default=0)
        if highest >= record.next_number[kind]:
            found.append(
                Fault(
                    ErrorCode.CONFLICT,
                    f"{where} gives {record.next_number[kind]} as the next {kind.value} number, but unit "
                    f"{kind.value}{highest:03} exists, so a number would be handed out twice.",
                    f"Tell the user that {where} was changed outside Blueprint: "
                    f"next_number.{kind.value} has to be {highest + 1}.",
                )
            )
    return found


def newer(raw: object, where: Path) -> Fault | None:
    version = raw.get("schema_version") if isinstance(raw, dict) else None
    if isinstance(version, int) and version > SCHEMA_VERSION:
        return Fault(
            ErrorCode.ENVIRONMENT,
            f"{where} has schema version {version}; this Blueprint reads up to version {SCHEMA_VERSION}.",
            "Tell the user to update the Blueprint plugin.",
        )
    return None


def read_record(folder: Path, *, newer_refused: bool = True) -> RecordFile | Fault:
    # What the file holds, or the first thing wrong with it. A file from a newer Blueprint is refused, not judged;
    # without newer_refused it is a fault, for a caller that only looks at the record on the way to another.
    path = folder / RECORD_FILE
    data = path.read_bytes()
    try:
        # Decoded here, not by the JSON reader: a record file is UTF-8, and the reader would also take UTF-16 or a BOM.
        raw = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):  # not JSON, not UTF-8 text, or nested too deeply to read
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} is not valid JSON.",
            f"Tell the user that {path} was changed outside Blueprint and has to be repaired by hand.",
        )
    too_new = newer(raw, path)
    if too_new is not None:
        if newer_refused:
            raise too_new.refusal()
        return too_new
    try:
        # Strict, from the text: true is not a counter and "3" is not a number, as the PR check will also hold.
        record = RecordFile.model_validate_json(data, strict=True)
    except ValidationError as error:
        # The fix names no cause: an earlier Blueprint may have written the file so, or it was changed by hand.
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} is not a valid record file.",
            f"Tell the user that {path} does not fit the format this Blueprint reads and has to be repaired by hand. "
            f"To fix in it: {field_errors(error, unknown_field='remove this field')}.",
        )
    if record.short_name != folder.name:
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} names the record {record.short_name!r}, but its folder is {folder.name!r}.",
            f"Tell the user that short_name in {path} has to be {folder.name!r}, the folder's name.",
        )
    return record


def load(folder: Path) -> RecordFile:
    # The folder is one the tree found. Listed before the record file is read: a unit's counter is saved before
    # its file is written, so a unit created meanwhile can never be seen with the counter from before it.
    present = unit_numbers(folder)
    record = read_record(folder)
    if isinstance(record, Fault):
        raise record.refusal()
    for fault in counter_faults(record, present, folder / RECORD_FILE):
        raise fault.refusal()
    return record


def top_folder(root: Path) -> Path:
    # Only the top record is placed by its short name alone; every other one goes beneath a record.
    folders = [folder for named in tree.records(root).values() for folder in named]
    if folders:
        depth = min(len(folder.parts) for folder in folders)
        tops = sorted(str(folder) for folder in folders if len(folder.parts) == depth)
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"The tree already has its top record, in {', '.join(tops)}.",
            "A tree has one top record. `blueprint record create --under <short_name>` creates a record beneath "
            "a system record in it.",
        )
    return root / RECORDS_FOLDER


def under_folder(root: Path, under: str) -> Path:
    folder = tree.find(root, under)
    if SYSTEM not in load(folder).types:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The record was not created. --under: {under!r} is not a record with the type {SYSTEM}.",
            f"Only a {SYSTEM} record holds other records. Name a {SYSTEM} record with --under.",
        )
    return folder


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


def take_number(folder: Path, record: RecordFile, kind: Kind) -> int:
    # The caller holds the lock of the folder and loaded the record inside it, so no other process
    # reads the same counter before it is saved; the lock is not taken here, since it does not nest.
    number = record.next_number[kind]
    counters = record.next_number | {kind: number + 1}
    # Saved before the number is used, so a number that was handed out is never handed out again.
    repo.write_json(folder / RECORD_FILE, record.model_dump(mode="json") | {"next_number": counters})
    return number
