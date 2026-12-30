from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FOLDER
from blueprint.record import store as records
from blueprint.record.faults import refuse_damaged
from blueprint.record.loaded import Loaded, Records
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree
from blueprint.unit import store
from blueprint.unit.references import references_to
from blueprint.unit.store import Units

REMOVE = Usage(
    "blueprint unit remove <short_name> --unit <number> [--unit <number>]...",
    positional="short_name",
    lists=frozenset({"unit"}),
)


def owners(units: Units, numbers: frozenset[str]) -> dict[str, str]:
    # The units left behind that name one being removed in of.
    return {number: unit.of for number, unit in units.sound.items() if unit.of in numbers and number not in numbers}


def files_of(folder: Path, numbers: list[str]) -> list[Path]:
    # A unit's file and, when it has one, its links file, which describes that unit alone.
    found = []
    for number in numbers:
        found.append(store.unit_file(folder, number))
        if links.links_file(folder, number).is_file():
            found.append(links.links_file(folder, number))
    return found


def delete(record: Loaded, numbers: list[str]) -> None:
    # The caller holds the record's lock.
    root, folder, short_name, units = record.root, record.folder, record.short_name, record.units
    missing = [number for number in numbers if number not in units.numbers]
    if missing:
        raise RefusalError(
            ErrorCode.NOT_FOUND,
            f"The record in {folder} has no unit {', '.join(missing)}; nothing was removed.",
            f"Its units: {', '.join(units.numbers) or 'none yet'}.",
        )
    removed = frozenset(numbers)
    # A damaged unit left behind may belong to one of them; one that goes is not needed.
    left = Units(units.sound, {number: unit for number, unit in units.faulty.items() if number not in removed})
    refuse_damaged(root, {short_name: record.damaged_units(left)})
    belonging = owners(units, removed)
    files = files_of(folder, numbers)
    others = [found for named in tree.records(root).values() for found in named]
    referring = references_to(short_name, others, removed, frozenset(files))
    if belonging or referring:
        listed = [f"{number} belongs to {of}" for number, of in sorted(belonging.items())]
        listed += [f"{path} names {', '.join(named)}" for path, named in referring.items()]
        hint = (
            "Remove those units in the same call, or revise each so it no longer names them, then remove again. "
            "When a unit was replaced, the lesson goes in a rejected approach."
        )
        if any(f"/{LINKS_FOLDER}/" in path for path in referring):
            hint += links.RELINK
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"Other units still refer to the ones to remove: {'; '.join(listed)}. Nothing was removed.",
            hint,
        )
    changed = repo.uncommitted(root, files)
    if changed:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"Files of the units to remove are not as git holds them: {', '.join(changed)}. Nothing was removed.",
            repo.COMMIT_FIRST,
        )
    repo.discard(files)


def remove(args: list[str]) -> dict[str, object]:
    parsed = parse(args, REMOVE)
    short_name = parsed.positional
    records.check_short_name(short_name)
    numbers = list(dict.fromkeys(parsed.lists["unit"]))
    if not numbers:
        raise RefusalError(ErrorCode.INVALID_INPUT, "No unit was given.", f"Run it as: {REMOVE.text}")
    store.check_numbers(numbers)
    root = repo.repo_root()
    found = Records(root).find(short_name)
    with repo.locked(found.folder):
        delete(found, numbers)
    return {"removed": numbers, "folder": str(found.folder)}
