import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from blueprint.record.model import SHORT_NAME, SHORT_NAME_SHAPE, RecordFile
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors
from blueprint.tree.store import RECORD_FILE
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


def read_record(folder: Path) -> RecordFile | Fault:
    # What the file holds, or the first thing wrong with it.
    path = folder / RECORD_FILE
    data = path.read_bytes()
    try:
        # Decoded here, not by the JSON reader: a record file is UTF-8, and the reader would also take UTF-16 or a BOM.
        json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):  # not JSON, not UTF-8 text, or nested too deeply to read
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} is not valid JSON.",
            f"Tell the user that {path} was changed outside Blueprint and has to be repaired by hand.",
        )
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


def take_number(folder: Path, record: RecordFile, kind: Kind) -> int:
    # The caller holds the lock of the folder and loaded the record inside it, so no other process
    # reads the same counter before it is saved; the lock is not taken here, since it does not nest.
    number = record.next_number[kind]
    counters = record.next_number | {kind: number + 1}
    # Saved before the number is used, so a number that was handed out is never handed out again.
    repo.write_json(folder / RECORD_FILE, record.model_dump(mode="json") | {"next_number": counters})
    return number
