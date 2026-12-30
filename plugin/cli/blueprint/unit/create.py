from blueprint.record import store as records
from blueprint.record.faults import damaged_units, sound_outline
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.tree import store as tree
from blueprint.unit import store
from blueprint.unit.model import Kind, NewUnit, UnitFile
from blueprint.unit.schema import SCHEMA
from blueprint.unit.store import Units
from blueprint.unit.writing import check_links, check_of, check_place, check_title, reply

CREATE = Usage(
    "blueprint unit create <short_name> --kind <letter>, with the unit as JSON on standard input",
    positional="short_name",
    singles=frozenset({"kind"}),
)


def chosen_kind(given: str | None) -> Kind:
    if given is not None and given in set(Kind):
        return Kind(given)
    what = "No kind was given." if given is None else f"{given!r} is not a kind of unit."
    raise RefusalError(ErrorCode.INVALID_INPUT, what, f"Name it with --kind and its letter. {Kind.described()}")


def repeated(units: Units, new: NewUnit, kind: Kind) -> UnitFile | None:
    # A create that repeats a unit in every field is the same write again, after a lost reply; one that
    # matches only its title is refused by the title check.
    wanted = new.model_dump(exclude_none=True)
    for unit in units.sound.values():
        if unit.kind is kind and unit.model_dump(exclude={"id"}, exclude_none=True) == wanted:
            return unit
    return None


def create(args: list[str]) -> dict[str, object]:
    parsed = parse(args, CREATE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    kind = chosen_kind(parsed.singles.get("kind"))
    new = read_model(NewUnit, SCHEMA.text, "The unit was not created.")
    root = repo.repo_root()
    folder = tree.find(root, short_name)
    # One lock over the checks and the writes: two calls cannot both pass the title check or take one number.
    with repo.locked(folder):
        record = records.load(folder)
        units = store.read_units(folder, store.unit_numbers(folder))
        outline = sound_outline(root, folder, record.types, {short_name: damaged_units(folder, units)})
        same = repeated(units, new, kind)
        if same is not None:
            return reply(folder, same)
        check_of(folder, units.numbers, new, None)
        check_links(root, folder, units.numbers, new, None)
        check_place(folder, record, outline, new, None)
        check_title(folder, units, new, kind, None)
        # Taken only once every check passed, so a refused unit uses up no number.
        number = f"{kind.value}{records.take_number(folder, record, kind):03}"
        unit = UnitFile(id=number, **new.model_dump())
        store.write_unit(folder, unit)
    return reply(folder, unit)
