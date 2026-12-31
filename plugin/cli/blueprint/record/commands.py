from collections import Counter
from enum import StrEnum
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.code import shown as shown_links
from blueprint.links.model import UnitState
from blueprint.outline.places import applied
from blueprint.record import creation, removal, store
from blueprint.record.coverage import cover
from blueprint.record.creation import SCHEMA_COMMAND
from blueprint.record.faults import refuse_damaged
from blueprint.record.loaded import Loaded, Records
from blueprint.record.model import SYSTEM, NewRecord
from blueprint.record.size import size_fields
from blueprint.record.state import components, state_of
from blueprint.record.structure import structure_issues
from blueprint.record.text import flat_text, outline_text
from blueprint.record.validation import issues_of
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.topics.model import TYPES, TypeName
from blueprint.tree import store as tree
from blueprint.tree.store import TREE_INIT
from blueprint.unit import citations
from blueprint.unit.store import check_numbers

SCHEMA = Usage(f"{SCHEMA_COMMAND} [--type <name>]...", lists=frozenset({"type"}))
CREATE = Usage(
    "blueprint record create --under <short_name>, with the record as JSON on standard input",
    singles=frozenset({"under"}),
)


class Format(StrEnum):
    JSON = "json"
    TEXT = "text"


NOT_LINKED = {"state": UnitState.PLANNED.value, "anchors": [], "proofs": []}
SHOW = Usage(
    f"blueprint record show <short_name> [--unit <number>]... [--titles] [--format {'|'.join(Format)}] [--citations] "
    "[--links]",
    positional="short_name",
    lists=frozenset({"unit"}),
    singles=frozenset({"format"}),
    switches=frozenset({"citations", "links", "titles"}),
)
REMOVE = Usage("blueprint record remove <short_name>", positional="short_name")
VALIDATE = Usage(
    "blueprint record validate [<short_name>]",
    positional="short_name",
    positional_optional=True,
)


def chosen_types(given: list[str]) -> list[TypeName]:
    unknown = [name for name in given if name not in set(TypeName)]
    if unknown:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"Not a type: {', '.join(repr(name) for name in unknown)}.",
            f"Name types with --type, one flag each. {TypeName.described()}",
        )
    return [TypeName(name) for name in dict.fromkeys(given)]


def schema(args: list[str]) -> dict[str, object]:
    named = chosen_types(parse(args, SCHEMA).lists["type"])
    types = {name.value: TYPES[name].detail() if name in named else {"description": name.about} for name in TypeName}
    reply: dict[str, object] = {"schema": NewRecord.model_json_schema(), "types": types}
    if not named:
        reply["detail"] = (
            f"`{SCHEMA_COMMAND} --type <name>` returns a type's topics and required sections; "
            "repeat --type for several."
        )
    return reply


def missing_under(root: Path) -> RefusalError:
    found = tree.records(root)
    if not found:
        hint = (
            f"There is no tree yet. `{TREE_INIT}` creates its top record, from the same JSON on standard input; "
            "every other record is created beneath one with --under."
        )
    else:
        hint = f"Name the {SYSTEM} record it goes beneath with --under. Records here: {', '.join(found)}."
    return RefusalError(ErrorCode.INVALID_INPUT, "The record was not created: --under is missing.", hint)


def create(args: list[str]) -> dict[str, object]:
    under = parse(args, CREATE).singles.get("under")
    root = repo.repo_root()
    if under is None:
        raise missing_under(root)
    store.check_short_name(under)
    return creation.created(root, under)


def wanted_units(asked: list[str], present: list[str], folder: Path) -> list[str]:
    check_numbers(asked)
    missing = [unit for unit in asked if unit not in present]
    if missing:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {', '.join(missing)}.",
            f"Its units: {', '.join(present) or 'none yet'}.",
        )
    return list(dict.fromkeys(asked)) or present


def chosen_format(given: str) -> Format:
    if given not in set(Format):
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{given!r} is not a format.",
            f"Name one of: {', '.join(Format)}. Without --format, a record is returned as {Format.JSON}.",
        )
    return Format(given)


def damaged_in_view(record: Loaded) -> dict[str, list[Path]]:
    # The damaged files a view of the whole record would be made from, but for its outline.
    damaged = {record.short_name: record.damaged_units(record.units) + record.damaged_links(record.links)}
    # The state of a system is computed from the links files of the components beneath it, and record.json says which
    # records are components: one that cannot be used is refused.
    for below in record.beneath if record.is_system else []:
        _ = below.types
    for component in components(record):
        if component is not record:
            damaged[component.short_name] = component.damaged_links(component.links)
    return damaged


def show(args: list[str]) -> dict[str, object]:
    parsed = parse(args, SHOW)
    short_name = parsed.positional
    store.check_short_name(short_name)
    shape = chosen_format(parsed.singles.get("format", Format.JSON))
    flat = bool(parsed.lists["unit"])
    titles = "titles" in parsed.switches
    root = repo.repo_root()
    found = Records(root).find(short_name)
    record = found.record
    asked = wanted_units(parsed.lists["unit"], found.numbers, found.folder)
    # With --unit the reply is about the units asked for: no other file is read, and a damaged one does not stop it.
    units = found.units_of(asked)
    fields: dict[str, object] = record.model_dump(mode="json")
    shown: dict[str, object] = {"record": fields, "folder": str(found.folder)}
    stored = (
        {"titles": {number: unit.title for number, unit in units.sound.items()}}
        if titles
        else {"units": {number: unit.stored() for number, unit in units.sound.items()}}
    )
    if flat:
        # The state of a system is read from every record beneath it, so a call about some units skips it.
        unread = found.damaged_links(found.links_of(asked)) if "links" in parsed.switches else []
        refuse_damaged(root, {short_name: found.damaged_units(units) + unread})
        shown |= {"text": flat_text(record, units.sound, titles)} if shape is Format.TEXT else stored
    else:
        outline = found.sound_outline(damaged_in_view(found))
        state = state_of(found)
        fields |= state.fields()
        shown |= size_fields(units.sound)
        coverage = cover(applied(record.types, outline), units.sound)
        shown |= coverage.misplaced_fields(short_name)
        shown |= (
            {"text": outline_text(record, state.state, coverage, titles)}
            if shape is Format.TEXT
            else stored | coverage.outline_fields()
        )
    if titles:
        shown["detail"] = f"`blueprint record show {short_name} --unit <number>` returns a unit in full."
    if "citations" in parsed.switches:
        # Both directions at once, for every unit shown; what cites a unit is read from the whole tree.
        shown["citations"] = citations.of_units(found, asked)
    if "links" in parsed.switches:
        # Of a system's units, only those that were linked are shown (links:D042).
        linked = found.links_of(asked).sound
        unlinked = links.planned(asked, linked, system=found.is_system)
        shown["links"] = {
            number: shown_links(root, linked[number]) if number in linked else NOT_LINKED
            for number in asked
            if number in linked or number in unlinked
        }
    return shown


def validate_all(root: Path) -> dict[str, object]:
    # Only what is broken, and only how much of what kind: the detail is asked for one record at a time.
    records = Records(root)
    every = records.all()
    structure = structure_issues(records)
    counted: dict[str, Counter[str]] = {}
    for record in every:
        found = issues_of(record) + structure[record.folder]
        if found:
            # A name two folders hold sums their issues: the summary is by name, and a name is meant to be unique.
            counted.setdefault(record.short_name, Counter()).update(issue.kind.value for issue in found)
    invalid = {name: {"issues": kinds.total(), "kinds": dict(kinds)} for name, kinds in counted.items()}
    return {
        "valid": not invalid,
        "checked": len(every),
        "invalid": invalid,
        "detail": "`blueprint record validate <short_name>` returns a record's issues, each with its fix.",
    }


def validate(args: list[str]) -> dict[str, object]:
    short_name = parse(args, VALIDATE).positional
    if short_name:
        store.check_short_name(short_name)
    root = repo.repo_root()
    if not short_name:
        return validate_all(root)
    record = Records(root).find(short_name)
    folder = record.folder
    # The whole tree is looked at: what sits beside the top record is the top record's fault.
    found = issues_of(record) + structure_issues(record.records)[folder]
    return {
        "folder": str(folder),
        "valid": not found,
        "issues": [issue.stored() for issue in found],
    }


def remove(args: list[str]) -> dict[str, object]:
    short_name = parse(args, REMOVE).positional
    store.check_short_name(short_name)
    root = repo.repo_root()
    with repo.locked(root):
        folder = removal.remove(root, short_name)
    return {"removed": short_name, "folder": str(folder)}


COMMANDS = [
    Command(
        "record",
        "schema",
        "Return the schema of the JSON that `record create` takes and the types; --type adds a type's topics.",
        schema,
    ),
    Command(
        "record",
        "create",
        "Create a record from JSON on standard input, beneath the system record named with --under.",
        create,
    ),
    Command(
        "record",
        "show",
        "Return a record: all its units, or the ones named with --unit, as JSON or as text; --titles gives only their "
        "numbers and titles, --citations adds what each unit cites and what cites it, --links its state, code and "
        "tests.",
        show,
    ),
    Command(
        "record",
        "validate",
        "Check a record as it stands on disk and return its issues; without a name, every record as a summary.",
        validate,
    ),
    Command(
        "record",
        "remove",
        "Delete a record's folder, once no other record refers to its units and no record sits inside it.",
        remove,
    ),
]
