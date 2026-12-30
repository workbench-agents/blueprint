from collections.abc import Collection
from pathlib import Path

from blueprint.links import store as links
from blueprint.outline.model import Outline
from blueprint.outline.store import outline_file, read_outline
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.stored import Faulty
from blueprint.topics.model import TypeName
from blueprint.unit.store import Units, unit_file

# Only `record validate` returns what a damaged file holds. A command that needs one is refused and points there.


def damaged_units(folder: Path, units: Units) -> list[Path]:
    return [unit_file(folder, number) for number in units.faulty]


def damaged_links(folder: Path, numbers: Collection[str]) -> list[Path]:
    _, faulty = links.of_units(folder, numbers)
    return [links.links_file(folder, number) for number in faulty]


def refuse_damaged(root: Path, damaged: dict[str, list[Path]]) -> None:
    # damaged holds, for each record by its short name, the files that cannot be used.
    if any(damaged.values()):
        raise refusal(root, damaged)


def sound_outline(root: Path, folder: Path, types: list[TypeName], damaged: dict[str, list[Path]]) -> Outline:
    # The record's outline, or the refusal that names it and the other damaged files the caller found.
    outline = read_outline(folder, types)
    if isinstance(outline, Faulty):
        # Named first, as it is repaired first: a unit's place is checked against it.
        raise refusal(root, damaged | {folder.name: [outline_file(folder), *damaged.get(folder.name, [])]})
    refuse_damaged(root, damaged)
    return outline


def refusal(root: Path, damaged: dict[str, list[Path]]) -> RefusalError:
    named = {short_name: paths for short_name, paths in damaged.items() if paths}
    files = [path.relative_to(root).as_posix() for paths in named.values() for path in paths]
    commands = [f"`blueprint record validate {short_name}`" for short_name in named]
    return RefusalError(
        ErrorCode.NOT_ALLOWED_NOW,
        f"Nothing was done. Damaged files, which cannot be used as written: {', '.join(files)}.",
        f"Repair them first: {', '.join(commands)} returns what each one holds and how it is repaired. Then run "
        "this command again.",
    )
