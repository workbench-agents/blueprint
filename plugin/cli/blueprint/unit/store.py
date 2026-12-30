from dataclasses import dataclass
from pathlib import Path

from blueprint.shared import repo
from blueprint.shared.args import Usage
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stored import Faulty, read
from blueprint.unit.model import UNIT_NUMBER, UNIT_NUMBER_SHAPE, UnitFile, kind_order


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


def chosen_unit(given: str | None, usage: Usage) -> str:
    if given is None:
        raise RefusalError(ErrorCode.INVALID_INPUT, "No unit was given.", f"Run it as: {usage.text}")
    check_numbers([given])
    return given


def check_present(folder: Path, units: Units, number: str) -> None:
    if number not in units.numbers:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {number}.",
            f"Its units: {', '.join(units.numbers) or 'none yet'}. "
            f"`blueprint unit create {folder.name} --kind <letter>` adds a new one.",
        )


def read_unit(path: Path) -> UnitFile | Faulty:
    unit = read(UnitFile, path)
    if isinstance(unit, UnitFile) and unit.id != path.stem:
        return Faulty(f"id: {unit.id} is not {path.stem}, the unit its file name says", unit.stored())
    return unit


def read_units(folder: Path, numbers: list[str]) -> Units:
    found = {number: read_unit(unit_file(folder, number)) for number in numbers}
    return Units(
        {number: unit for number, unit in found.items() if isinstance(unit, UnitFile)},
        {number: unit for number, unit in found.items() if isinstance(unit, Faulty)},
    )


def write_unit(folder: Path, unit: UnitFile) -> None:
    repo.write_json(unit_file(folder, unit.id), unit.stored())
