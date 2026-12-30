from blueprint.record import store as records
from blueprint.record.faults import sound_outline
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.stdin import read_model
from blueprint.tree import store as tree
from blueprint.unit import store
from blueprint.unit.model import Kind, NewUnit, UnitFile
from blueprint.unit.schema import SCHEMA
from blueprint.unit.store import chosen_unit
from blueprint.unit.writing import check_links, check_of, check_place, check_title, reply

REVISE = Usage(
    "blueprint unit revise <short_name> --unit <number>, with all the unit's fields as JSON on standard input",
    positional="short_name",
    singles=frozenset({"unit"}),
)


def revise(args: list[str]) -> dict[str, object]:
    parsed = parse(args, REVISE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    number = chosen_unit(parsed.singles.get("unit"), REVISE)
    new = read_model(NewUnit, SCHEMA.text, "The unit was not revised.")
    root = repo.repo_root()
    folder = tree.find(root, short_name)
    with repo.locked(folder):
        record = records.load(folder)
        units = store.read_units(folder, store.unit_numbers(folder))
        store.check_present(folder, units, number)
        # Other damaged units do not stop it: after a limit is lowered several are repaired, one by one.
        outline = sound_outline(root, folder, record.types, {})
        check_of(folder, units.numbers, new, number)
        check_links(root, folder, units.numbers, new, number)
        check_place(folder, record, outline, new, number)
        check_title(folder, units, new, Kind(number[0]), number)
        unit = UnitFile(id=number, **new.model_dump())
        store.write_unit(folder, unit)
    return reply(folder, unit)
