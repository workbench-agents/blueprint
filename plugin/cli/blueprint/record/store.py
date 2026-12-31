import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from blueprint.record.model import SHORT_NAME, SHORT_NAME_SHAPE, CounterFile, RecordFile
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors
from blueprint.tree.store import RECORD_FILE
from blueprint.unit.model import Kind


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


def counter_file(folder: Path, kind: Kind) -> Path:
    # A file for each kind, so that two branches that add units of different kinds do not conflict (unit-id:D002).
    return folder / f"next-{kind.value}.json"


def read_stored[M: BaseModel](model: type[M], path: Path, what: str) -> M | Fault:
    # What the file holds, or the first thing wrong with it.
    data = path.read_bytes()
    try:
        json.loads(data)
    except ValueError:
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} is not valid JSON.",
            f"Tell the user that {path} was changed outside Blueprint and has to be repaired by hand.",
        )
    try:
        return model.model_validate_json(data, strict=True)
    except ValidationError as error:
        # The fix names no cause: an earlier Blueprint may have written the file so, or it was changed by hand.
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} is not a valid {what} file.",
            f"Tell the user that {path} does not fit the format this Blueprint reads and has to be repaired by hand. "
            f"To fix in it: {field_errors(error, unknown_field='remove this field')}.",
        )


def read_record(folder: Path) -> RecordFile | Fault:
    path = folder / RECORD_FILE
    record = read_stored(RecordFile, path, "record")
    if isinstance(record, RecordFile) and record.short_name != folder.name:
        return Fault(
            ErrorCode.INVALID_INPUT,
            f"{path} names the record {record.short_name!r}, but its folder is {folder.name!r}.",
            f"Tell the user that short_name in {path} has to be {folder.name!r}, the folder's name.",
        )
    return record


def read_counter(folder: Path, kind: Kind) -> int | Fault:
    path = counter_file(folder, kind)
    if not path.exists():
        return 1  # no unit of this kind was made yet
    counter = read_stored(CounterFile, path, "counter")
    return counter if isinstance(counter, Fault) else counter.next_number


def counter_faults(folder: Path, counters: dict[Kind, int | Fault], ids: list[str]) -> dict[Kind, Fault]:
    found = {}
    for kind, counter in counters.items():
        if isinstance(counter, Fault):
            found[kind] = counter
            continue
        highest = max((int(unit[1:]) for unit in ids if unit[0] == kind), default=0)
        if highest >= counter:
            path = counter_file(folder, kind)
            needed = f'{{"next_number": {highest + 1}}}'
            if path.exists():
                problem = f"{path} gives {counter} as the next {kind.value} number"
                fix = f"{path} was changed outside Blueprint: it has to hold {needed}."
            else:
                problem = f"{path}, which holds the next {kind.value} number, is missing"
                fix = f"{path} was removed outside Blueprint: it has to be there and hold {needed}."
            found[kind] = Fault(
                ErrorCode.CONFLICT,
                f"{problem}, but unit {kind.value}{highest:03} exists, so a number would be handed out twice.",
                f"Tell the user that {fix}",
            )
    return found


def write_counter(folder: Path, kind: Kind, number: int) -> None:
    repo.write_json(counter_file(folder, kind), CounterFile(next_number=number).model_dump())
