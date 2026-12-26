from pathlib import Path

from pydantic import ValidationError

from blueprint.cli.args import Usage, parse
from blueprint.cli.command import Command
from blueprint.cli.reply import ErrorCode, Partial, RefusalError, field_errors
from blueprint.cli.stdin import read_input
from blueprint.links import store as links
from blueprint.links import code
from blueprint.links.model import LINKED_KINDS, LinksFile, NewLinks, UnitState
from blueprint.links.stale import shifted_since
from blueprint.outline import store as outlines
from blueprint.outline.model import Outline
from blueprint.record import store as records
from blueprint.tree import store as tree
from blueprint.record.model import SYSTEM, RecordFile
from blueprint.shared import repo
from blueprint.shared.faults import answered
from blueprint.unit import citations, removal, store
from blueprint.unit.model import FIRST_REVISION, Kind, NewUnit, UnitFile, unit_id, unit_revision
from blueprint.unit.store import Faulty, Units

SCHEMA = Usage("blueprint unit schema")
CREATE = Usage(
    "blueprint unit create <short_name> --kind <letter>, with the unit as JSON on standard input",
    positional="short_name",
    singles=frozenset({"kind"}),
)
REVISE = Usage(
    "blueprint unit revise <short_name> --unit <number>, with all the unit's fields as JSON on standard input",
    positional="short_name",
    singles=frozenset({"unit"}),
)

LINK = Usage(
    "blueprint unit link <short_name> --unit <number>, with its anchors and proofs as JSON on standard input",
    positional="short_name",
    singles=frozenset({"unit"}),
)

REMOVE = Usage(
    "blueprint unit remove <short_name> --unit <number> [--unit <number>]...",
    positional="short_name",
    lists=frozenset({"unit"}),
)


def schema(args: list[str]) -> dict[str, object]:
    parse(args, SCHEMA)
    return {
        "schema": NewUnit.model_json_schema(),
        "kinds": {kind.value: kind.about for kind in Kind},
        "link_schema": NewLinks.model_json_schema(),
    }


def chosen_kind(given: str | None) -> Kind:
    if given is not None and given in set(Kind):
        return Kind(given)
    what = "No kind was given." if given is None else f"{given!r} is not a kind of unit."
    raise RefusalError(ErrorCode.INVALID_INPUT, what, f"Name it with --kind and its letter. {Kind.described()}")


def chosen_unit(given: str | None, usage: Usage) -> str:
    if given is None:
        raise RefusalError(ErrorCode.INVALID_INPUT, "No unit was given.", f"Run it as: {usage.text}")
    store.check_numbers([given])
    return given


def written(number: str | None) -> NewUnit:
    try:
        return NewUnit.model_validate(read_input(SCHEMA.text))
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not {done(number)}. {field_errors(error)}",
            f"Fix every field named and send it again. `{SCHEMA.text}` returns the schema.",
        ) from None


def done(number: str | None) -> str:
    # number is the unit being revised, or None for a new unit, which has no number until every check passed.
    return "created" if number is None else "revised"


def check_of(folder: Path, present: list[str], new: NewUnit, number: str | None) -> None:
    if new.of is None or (new.of in present and new.of != number):
        return
    problem = f"{number} cannot belong to itself" if new.of == number else f"{folder} has no unit {new.of}"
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


def check_place(folder: Path, record: RecordFile, outline: Outline | Faulty, new: NewUnit, number: str | None) -> None:
    if new.topic is None:
        return
    places = outlines.places_of(outline, record.types)
    problem = places.problem(new.topic, new.section)
    if problem is None:
        return
    faulty = (
        f" Its {outlines.OUTLINE_FILE} is faulty, so only the places its types give it count until it is repaired: "
        f"{outlines.fix(folder.name)}"
        if isinstance(outline, Faulty)
        else ""
    )
    raise RefusalError(
        ErrorCode.INVALID_INPUT,
        f"The unit was not {done(number)}. Its place: {problem.text}.",
        f"The places {folder.name} allows: {places.listed()}. Name one of them in topic and section, or leave "
        f"both out. `blueprint outline revise {folder.name}` declares a section of the record's own.{faulty}",
    )


def check_title(folder: Path, titles: dict[str, str], new: NewUnit, kind: Kind, number: str | None) -> None:
    # A repeated create would otherwise add the same unit again under a second number.
    same = [
        other for other, title in titles.items() if other[0] == kind.value and title == new.title and other != number
    ]
    if same:
        raise RefusalError(
            ErrorCode.CONFLICT,
            f"The unit was not {done(number)}. {same[0]} in {folder} already has the title {new.title!r}.",
            f"If {same[0]} is the unit meant, `blueprint record show {folder.name} --unit {same[0]}` returns it "
            f"and `blueprint unit revise {folder.name} --unit {same[0]}` changes it. "
            "Otherwise give this unit another title.",
        )


def reply(
    folder: Path, unit: UnitFile, units: Units, outline: Outline | Faulty, wrote: str
) -> dict[str, object] | Partial:
    # The unit just written is sound, whatever its file held before.
    others = Units(units.sound, {other: faulty for other, faulty in units.faulty.items() if other != unit.number})
    fields: dict[str, object] = {"unit": unit.stored(), "folder": str(folder)}
    return answered(fields, folder.name, others, outline, wrote=wrote)


def repeated(units: Units, new: NewUnit, kind: Kind) -> UnitFile | None:
    # A create that repeats a unit in every field is the same write again, after a lost reply or to write a
    # links file the unit lacks; one that matches only its title is refused by the title check.
    wanted = new.model_dump(exclude_none=True)
    for unit in units.sound.values():
        if unit.kind is kind and unit.model_dump(exclude={"id"}, exclude_none=True) == wanted:
            return unit
    return None


def has_links(record: RecordFile, kind: Kind) -> bool:
    # A system's units are implemented only through its components (links:D013).
    return kind in LINKED_KINDS and SYSTEM not in record.types


def write_links(folder: Path, record: RecordFile, number: str) -> bool:
    # Returns whether it wrote one.
    if not has_links(record, Kind(number[0])) or links.links_file(folder, number).exists():
        return False
    links.write_planned(folder, number)
    return True


def create(args: list[str]) -> dict[str, object] | Partial:
    parsed = parse(args, CREATE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    kind = chosen_kind(parsed.singles.get("kind"))
    new = written(None)
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        # One lock over the checks and the writes: two calls cannot both pass the title check or take one number.
        with repo.locked(folder):
            record = records.load(folder)
            units = store.read_units(folder, store.unit_numbers(folder))
            # Read for every unit, placed or not, so the reply says the same of one record whatever the unit.
            outline = outlines.read_outline(folder, record.types)
            same = repeated(units, new, kind)
            if same is not None:
                wrote = (
                    "its missing links file was written"
                    if write_links(folder, record, same.number)
                    else ("nothing was written")
                )
                return reply(folder, same, units, outline, f"{same.number} was there already, and {wrote}.")
            check_of(folder, units.numbers, new, None)
            check_links(root, folder, units.numbers, new, None)
            check_place(folder, record, outline, new, None)
            check_title(folder, units.titles(), new, kind, None)
            if has_links(record, kind):
                links.make_folder(folder)
            # Taken only once every check passed, so a refused unit uses up no number.
            number = f"{kind.value}{records.take_number(folder, record, kind):03}"
            unit = UnitFile(id=unit_id(number, FIRST_REVISION), **new.model_dump())
            store.write_unit(folder, unit)
            write_links(folder, record, number)
    return reply(folder, unit, units, outline, f"{number} was created.")


def revise(args: list[str]) -> dict[str, object] | Partial:
    parsed = parse(args, REVISE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    number = chosen_unit(parsed.singles.get("unit"), REVISE)
    new = written(number)
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        with repo.locked(folder):
            record = records.load(folder)
            units = store.read_units(folder, store.unit_numbers(folder))
            # Read for every unit, placed or not, so the reply says the same of one record whatever the unit.
            outline = outlines.read_outline(folder, record.types)
            check_present(folder, units, number)
            kept = units.id_of(number)
            if kept is None:
                path = store.unit_file(folder, number)
                raise RefusalError(
                    ErrorCode.INVALID_INPUT,
                    f"The unit was not revised. {path} holds no id of {number} that can be read, so none can be kept.",
                    f"Tell the user that {path} has to be repaired by hand: "
                    f"its id is {number}, a dot and its revision, such as {number}.01.",
                )
            check_of(folder, units.numbers, new, number)
            check_links(root, folder, units.numbers, new, number)
            check_place(folder, record, outline, new, number)
            check_title(folder, units.titles(), new, Kind(number[0]), number)
            # The id stays as it is, revision included, until the revision rule of unit-id:D004 is built.
            unit = UnitFile(id=kept, **new.model_dump())
            store.write_unit(folder, unit)
    return reply(folder, unit, units, outline, f"{number} was revised.")


def check_present(folder: Path, units: Units, number: str) -> None:
    if number not in units.numbers:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {number}.",
            f"Its units: {', '.join(units.numbers) or 'none yet'}. "
            f"`blueprint unit create {folder.name} --kind <letter>` adds a new one.",
        )


def to_link() -> NewLinks:
    try:
        return NewLinks.model_validate(read_input(SCHEMA.text))
    except ValidationError as error:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {field_errors(error)}",
            f"Fix every field named and send it again. `{SCHEMA.text}` returns the schema, as link_schema.",
        ) from None


def linkable(folder: Path, record: RecordFile, units: Units, number: str) -> UnitFile:
    check_present(folder, units, number)
    if not has_links(record, Kind(number[0])):
        why = (
            "a system's units are carried out only through its components"
            if number[0] in LINKED_KINDS
            else "a rejected approach is carried out by no code"
        )
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {number} of {folder.name} has no links file: {why}.",
            "Link a decision or a constraint of a component record instead.",
        )
    unit = units.sound.get(number)
    if unit is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The unit was not linked. {number}.json is faulty: {units.faulty[number].problems}",
            f"Repair the unit first. {units.fix(folder.name, number)}",
        )
    return unit


def check_shifted(root: Path, folder: Path, number: str, new: NewLinks) -> None:
    path = links.links_file(folder, number)
    kept = links.read_links(path) if path.is_file() else None
    if not isinstance(kept, LinksFile):
        return
    shifted = shifted_since(root, kept, {"anchors": new.anchors, "proofs": new.proofs})
    if shifted:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"The unit was not linked. {'; '.join(shifted)}.",
            "The file changed since the unit was linked. Send each place with the lines its code is at now. If you "
            "mean what stands at the old lines, link them with one line more, above or below, first, then send them as "
            "they are.",
        )


def link(args: list[str]) -> dict[str, object]:
    parsed = parse(args, LINK)
    short_name = parsed.positional
    records.check_short_name(short_name)
    number = chosen_unit(parsed.singles.get("unit"), LINK)
    new = to_link()
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        with repo.locked(folder):
            record = records.load(folder)
            unit = linkable(folder, record, store.read_units(folder, store.unit_numbers(folder)), number)
            check_shifted(root, folder, number, new)
            wrong = code.problems(root, {"anchors": new.anchors, "proofs": new.proofs})
            if wrong:
                raise RefusalError(
                    ErrorCode.INVALID_INPUT,
                    f"The unit was not linked. {'; '.join(wrong)}.",
                    "An anchor or a proof is lines of a file git holds, outside a .links folder, counted from 1, not "
                    "all empty, and found only once in the file. Name the lines the code or the test is on, with its "
                    "path from the repository root, then send it again.",
                )
            references, unread = citations.revisions(root, folder, number)
            if unread:
                raise RefusalError(
                    ErrorCode.NOT_ALLOWED_NOW,
                    f"The unit was not linked. Of the units it cites: {'; '.join(problem for problem, _ in unread)}.",
                    f"{' '.join(dict.fromkeys(fix for _, fix in unread))} Then link it again.",
                )
            links_now = LinksFile(
                state=UnitState.IMPLEMENTED,
                revision=unit_revision(unit.id),
                anchors=code.taken(root, new.anchors),
                proofs=code.taken(root, new.proofs),
                references=references,
            )
            path = links.links_file(folder, number)
            # A repeated call writes nothing, so the commit that last wrote the file stays its baseline (links:D008).
            written_now = not path.is_file() or path.read_bytes() != repo.json_text(links_now.stored()).encode()
            if written_now:
                links.write_links(folder, number, links_now)
    return {
        "unit": number,
        "links": links_now.stored(),
        "folder": str(folder),
        "written": written_now,
        # A unit with no proof is linked, and counted as a gap (links:D014).
        "gaps": [] if new.proofs else ["no_proof"],
    }


def remove(args: list[str]) -> dict[str, object]:
    parsed = parse(args, REMOVE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    numbers = list(dict.fromkeys(parsed.lists["unit"]))
    if not numbers:
        raise RefusalError(ErrorCode.INVALID_INPUT, "No unit was given.", f"Run it as: {REMOVE.text}")
    store.check_numbers(numbers)
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        with repo.locked(folder):
            removal.remove(root, folder, numbers)
    return {"removed": numbers, "folder": str(folder)}


COMMANDS = [
    Command(
        "unit",
        "schema",
        "Return the schema of the JSON that `unit create` and `unit revise` take, and of what `unit link` takes.",
        schema,
    ),
    Command("unit", "create", "Add a unit to a record, from JSON on standard input; the number is filled in.", create),
    Command("unit", "revise", "Overwrite a unit of a record with JSON on standard input; its id stays.", revise),
    Command(
        "unit",
        "link",
        "Link a unit to the lines of code and of tests that carry it out, from JSON on standard input.",
        link,
    ),
    Command(
        "unit",
        "remove",
        "Delete units of a record, each named with --unit, once nothing left behind refers to them.",
        remove,
    ),
]
