import json
import math
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError, field_errors
from blueprint.unit.model import UNIT_NUMBER, UNIT_NUMBER_SHAPE, UnitFile, kind_order


@dataclass(frozen=True)
class Faulty:
    problems: str
    content: object


def revise_fix(short_name: str, number: str, held: Faulty) -> str:
    send = f"to `blueprint unit revise {short_name} --unit {number}`"
    named = held.content.get("id") if isinstance(held.content, dict) else None
    if isinstance(named, str) and UNIT_NUMBER.fullmatch(named) and named != number:
        # Repaired from what the file holds, one unit would become a copy of the other.
        return (
            f"Its file holds {named}, so do not send what `content` holds: take the text of {number} from git, and "
            f"send all its fields but `id` {send}."
        )
    return f"Send all the fields of {number} but `id`, corrected from what `content` holds, {send}."


@dataclass(frozen=True)
class Units:
    sound: dict[str, UnitFile]
    faulty: dict[str, Faulty]

    @property
    def numbers(self) -> list[str]:
        return [*self.sound, *self.faulty]


def unit_file(folder: Path, number: str) -> Path:
    return folder / f"{number}.json"


def unit_numbers(folder: Path) -> list[str]:
    numbers = [path.stem for path in folder.glob("*.json") if UNIT_NUMBER.fullmatch(path.stem) and path.is_file()]
    return sorted(numbers, key=kind_order)


def check_numbers(numbers: list[str]) -> None:
    malformed = [number for number in numbers if not UNIT_NUMBER.fullmatch(number)]
    if malformed:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"Not a unit number: {', '.join(malformed)}.",
            f"A unit number is {UNIT_NUMBER_SHAPE}.",
        )


def not_json(constant: str) -> object:
    raise ValueError(constant)


def finite(number: str) -> float:
    value = float(number)
    if not math.isfinite(value):
        raise ValueError(number)
    return value


def as_far_as_read(data: bytes) -> object:
    # What a damaged file holds, so the agent can correct it: its JSON, or its text when a reply cannot hold it.
    try:
        # NaN and Infinity are not JSON, and a number as large as 1e999 reads as infinity;
        # passed on, either would turn the reply into an internal error.
        return json.loads(data, parse_constant=not_json, parse_float=finite)
    except (ValueError, RecursionError):
        return data.decode(errors="replace")


def read_unit(path: Path) -> UnitFile | Faulty:
    data = path.read_bytes()
    try:
        # Strict, from the text, as for record.json: a file is held to the model exactly.
        unit = UnitFile.model_validate_json(data, strict=True)
    except ValidationError as error:
        return Faulty(field_errors(error), as_far_as_read(data))
    if unit.id != path.stem:
        return Faulty(f"id: {unit.id} is not {path.stem}, the unit its file name says", unit.stored())
    return unit


def read_units(folder: Path, numbers: list[str]) -> Units:
    read = {number: read_unit(unit_file(folder, number)) for number in numbers}
    return Units(
        {number: unit for number, unit in read.items() if isinstance(unit, UnitFile)},
        {number: unit for number, unit in read.items() if isinstance(unit, Faulty)},
    )


def write_unit(folder: Path, unit: UnitFile) -> None:
    repo.write_json(unit_file(folder, unit.id), unit.stored())
