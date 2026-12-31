from pathlib import Path

from blueprint.outline.model import Outline
from blueprint.outline.places import applied
from blueprint.record.model import RecordFile
from blueprint.record.tree import in_loop
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.unit import citations
from blueprint.unit.model import Kind, NewUnit, UnitFile
from blueprint.unit.store import Units


def done(number: str | None) -> str:
    # number is the unit being revised, or None for a new unit, which has no number until every check passed.
    return "created" if number is None else "revised"


def check_of(folder: Path, units: Units, new: NewUnit, number: str | None) -> None:
    present = units.numbers
    if new.of is None:
        return
    if new.of == number:
        problem = f"{number} cannot belong to itself"
    elif new.of not in present:
        problem = f"{folder} has no unit {new.of}"
    elif number and in_loop(number, units.sound | {number: UnitFile(id=number, **new.model_dump())}):
        # No unit belongs to a new one yet, so only a revise can close a loop.
        problem = f"{new.of} already belongs to {number}, directly or through other units"
    else:
        return
    raise RefusalError(
        ErrorCode.INVALID_INPUT,
        f"The unit was not {done(number)}. of: {problem}.",
        f"Its units: {', '.join(present) or 'none yet'}. Name another one in of, or leave of out.",
    )


def check_links(root: Path, folder: Path, present: list[str], new: NewUnit, number: str | None) -> None:
    lookup = citations.Lookup(root, folder.name, present)
    found = citations.problems(new.model_dump(include={"title", "statement", "why"}), number, lookup)
    if not found:
        return
    raise RefusalError(
        ErrorCode.INVALID_INPUT,
        f"The unit was not {done(number)}. Its links: {'; '.join(found)}.",
        f"A link is {citations.SHAPE}, in the statement or the why. Correct or remove each link named, then send "
        "it again; `blueprint record show <short_name>` lists a record's units.",
    )


def check_place(folder: Path, record: RecordFile, outline: Outline, new: NewUnit, number: str | None) -> None:
    if new.topic is None:
        return
    places = applied(record.types, outline)
    problem = places.problem(new.topic, new.section)
    if problem is None:
        return
    raise RefusalError(
        ErrorCode.INVALID_INPUT,
        f"The unit was not {done(number)}. Its place: {problem.text}.",
        f"The places {folder.name} allows: {places.listed()}. Name one of them in topic and section, or leave "
        f"both out. `blueprint outline revise {folder.name}` declares a section of the record's own.",
    )


def check_title(folder: Path, units: Units, new: NewUnit, kind: Kind, number: str | None) -> None:
    # A repeated create would otherwise add the same unit again under a second number.
    same = [
        other
        for other, unit in units.sound.items()
        if unit.kind is kind and unit.title == new.title and other != number
    ]
    if same:
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"The unit was not {done(number)}. {same[0]} in {folder} already has the title {new.title!r}.",
            f"If {same[0]} is the unit meant, `blueprint record show {folder.name} --unit {same[0]}` returns it "
            f"and `blueprint unit revise {folder.name} --unit {same[0]}` changes it. "
            "Otherwise give this unit another title.",
        )


def reply(folder: Path, unit: UnitFile) -> dict[str, object]:
    return {"unit": unit.stored(), "folder": str(folder)}
