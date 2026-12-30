import re
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FILE, LINKS_FOLDER, REFERENCE_PATTERN, LinksFile
from blueprint.record.loaded import Loaded
from blueprint.unit.citations import by_unit
from blueprint.unit.store import unit_file

# What refers to the units of a record, which stops their removal.

REFERENCE = re.compile(rf"(?<![a-z0-9-]){REFERENCE_PATTERN.strip('^$')}(?![0-9])")


def referenced(record: Loaded, path: Path) -> set[str]:
    # The units a links file refers to: the keys of its references. Its other texts, such as the name of a place, may
    # mention a unit without relying on it. A damaged file is read as text, so nothing it refers to is missed.
    unit = LINKS_FILE.fullmatch(path.name)
    held = record.links_file(unit[1]) if unit else links.read_links(path)
    if isinstance(held, LinksFile):
        return set(held.references)
    return set(REFERENCE.findall(path.read_text(encoding="utf-8", errors="replace")))


def references_to(
    short_name: str,
    records: list[Loaded],
    numbers: frozenset[str] | None = None,
    skipped: frozenset[Path] = frozenset(),
) -> dict[str, list[str]]:
    # A unit file refers by its wikilinks, a links file by its references. A damaged one is read as text, so what it
    # refers to still counts.
    # numbers narrows it to some units of the record; skipped files are the ones being removed with them.
    found: dict[str, list[str]] = {}
    for record in records:
        folder = record.folder
        units = [unit_file(folder, number) for number in record.numbers]
        held = folder / LINKS_FOLDER
        # iterdir, as glob passes over a folder it may not read, and a reference in it would be missed.
        linked = [path for path in held.iterdir() if path.suffix == ".json"] if held.is_dir() else []
        for path in sorted([*units, *linked]):
            if not path.is_file() or path in skipped:
                continue
            targets = by_unit(record, path.stem) if path.parent == folder else referenced(record, path)
            named = []
            for target in sorted(targets):
                name, _, number = target.partition(":")
                if name == short_name and (numbers is None or number in numbers):
                    named.append(target)
            if named:
                found[f"{folder.name}/{path.relative_to(folder)}"] = named
    return found
