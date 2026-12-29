from collections import Counter
from enum import StrEnum
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import UnitState
from blueprint.outline.model import Outline
from blueprint.outline.places import applied
from blueprint.record import removal, store
from blueprint.record.coverage import cover
from blueprint.record.faults import damaged_links, damaged_units, refuse_damaged, sound_outline
from blueprint.record.model import SYSTEM, NewRecord, RecordFile
from blueprint.record.size import size_fields
from blueprint.record.state import components, state_of
from blueprint.record.structure import structure_issues
from blueprint.record.text import flat_text, outline_text
from blueprint.record.validation import issues_of
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stdin import read_model
from blueprint.topics.model import TYPES, TypeName
from blueprint.tree import store as tree
from blueprint.tree.store import TREE_INIT
from blueprint.unit import citations
from blueprint.unit.store import Units, check_numbers, read_units, unit_numbers

SCHEMA_COMMAND = "blueprint record schema"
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
    f"blueprint record show <short_name> [--unit <number>]... [--format {'|'.join(Format)}] [--citations] [--links]",
    positional="short_name",
    lists=frozenset({"unit"}),
    singles=frozenset({"format"}),
    switches=frozenset({"citations", "links"}),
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


def created(root: Path, under: str | None) -> dict[str, object]:
    # What record create and tree init share: the record from standard input, written at its place.
    new = read_model(NewRecord, SCHEMA_COMMAND, "The record was not created.")
    with repo.file_errors_refused():
        record, folder = store.create(root, new, under)
    return {"record": record.model_dump(mode="json"), "folder": str(folder)}


def missing_under(root: Path) -> RefusalError:
    with repo.file_errors_refused():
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
    return created(root, under)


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


def damaged_in_view(folder: Path, loaded: RecordFile, units: Units) -> dict[str, list[Path]]:
    # The damaged files a view of the whole record would be made from, but for its outline.
    damaged = {folder.name: damaged_units(folder, units) + damaged_links(folder, units.numbers)}
    # The state of a system is computed from the links files of the components beneath it.
    for component in components(folder, SYSTEM in loaded.types):
        if component != folder:
            damaged[component.name] = damaged_links(component, unit_numbers(component))
    return damaged


def show(args: list[str]) -> dict[str, object]:
    parsed = parse(args, SHOW)
    short_name = parsed.positional
    store.check_short_name(short_name)
    shape = chosen_format(parsed.singles.get("format", Format.JSON))
    flat = bool(parsed.lists["unit"])
    root = repo.repo_root()
    with repo.file_errors_refused():
        folder = tree.find(root, short_name)
        loaded = store.load(folder)
        present = unit_numbers(folder)
        asked = wanted_units(parsed.lists["unit"], present, folder)
        # With --unit the reply is about the units asked for: no other file is read, and a damaged one does not stop it.
        units = read_units(folder, asked)
        if flat:
            unread = damaged_links(folder, asked) if "links" in parsed.switches else []
            refuse_damaged(root, {short_name: damaged_units(folder, units) + unread})
            outline = Outline()
        else:
            outline = sound_outline(root, folder, loaded.types, damaged_in_view(folder, loaded, units))
    record: dict[str, object] = loaded.model_dump(mode="json")
    shown: dict[str, object] = {"record": record, "folder": str(folder)}
    stored = {"units": {number: unit.stored() for number, unit in units.sound.items()}}
    if flat:
        shown |= {"text": flat_text(loaded, units.sound)} if shape is Format.TEXT else stored
    else:
        # The state of a system is read from every record beneath it, so a call about some units skips it.
        with repo.file_errors_refused():
            state = state_of(folder, SYSTEM in loaded.types)
        record |= state.fields()
        shown |= size_fields(units.sound)
        coverage = cover(applied(loaded.types, outline), units.sound)
        shown |= coverage.misplaced_fields(short_name)
        shown |= (
            {"text": outline_text(loaded, state.state, coverage)}
            if shape is Format.TEXT
            else stored | coverage.outline_fields()
        )
    if "citations" in parsed.switches:
        # Both directions at once, for every unit shown; what cites a unit is read from the whole tree.
        with repo.file_errors_refused():
            shown["citations"] = citations.of_units(root, folder, asked)
    if "links" in parsed.switches:
        # Of a system's units, only those that were linked are shown (links:D042).
        with repo.file_errors_refused():
            found, _ = links.of_units(folder, asked)
        unlinked = links.planned(asked, found, system=SYSTEM in loaded.types)
        shown["links"] = {
            number: found[number].shown() if number in found else NOT_LINKED
            for number in asked
            if number in found or number in unlinked
        }
    return shown


def validate_all(root: Path) -> dict[str, object]:
    # Only what is broken, and only how much of what kind: the detail is asked for one record at a time.
    folders = [folder for named in tree.records(root).values() for folder in named]
    structure = structure_issues(root)
    counted: dict[str, Counter[str]] = {}
    for folder in folders:
        found = issues_of(root, folder) + structure[folder]
        if found:
            # A name two folders hold sums their issues: the summary is by name, and a name is meant to be unique.
            counted.setdefault(folder.name, Counter()).update(issue.kind.value for issue in found)
    invalid = {name: {"issues": kinds.total(), "kinds": dict(kinds)} for name, kinds in counted.items()}
    return {
        "valid": not invalid,
        "checked": len(folders),
        "invalid": invalid,
        "detail": "`blueprint record validate <short_name>` returns a record's issues, each with its fix.",
    }


def validate(args: list[str]) -> dict[str, object]:
    short_name = parse(args, VALIDATE).positional
    if short_name:
        store.check_short_name(short_name)
    root = repo.repo_root()
    with repo.file_errors_refused():
        if not short_name:
            return validate_all(root)
        folder = tree.find(root, short_name)
        # The whole tree is looked at: what sits beside the top record is the top record's fault.
        found = issues_of(root, folder) + structure_issues(root)[folder]
    return {
        "folder": str(folder),
        "valid": not found,
        "issues": [issue.stored() for issue in found],
    }


def remove(args: list[str]) -> dict[str, object]:
    short_name = parse(args, REMOVE).positional
    store.check_short_name(short_name)
    root = repo.repo_root()
    with repo.file_errors_refused(), repo.locked(root):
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
        "Return a record: all its units, or the ones named with --unit, as JSON or as text; --citations adds what "
        "each unit cites and what cites it, --links its state, code and tests.",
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
