from blueprint.shared.command import Command
from blueprint.unit.create import create
from blueprint.unit.link import link
from blueprint.unit.remove import remove
from blueprint.unit.revise import revise
from blueprint.unit.schema import schema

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
