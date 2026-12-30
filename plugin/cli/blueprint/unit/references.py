import re
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FOLDER, REFERENCE_PATTERN, LinksFile
from blueprint.unit.citations import in_file
from blueprint.unit.store import unit_file, unit_numbers

# What refers to the units of a record, which stops their removal.

REFERENCE = re.compile(rf"(?<![a-z0-9-]){REFERENCE_PATTERN.strip('^$')}(?![0-9])")


def referenced(path: Path) -> set[str]:
    # The units a links file refers to: the keys of its references. Its other texts, such as the name of a place, may
    # mention a unit without relying on it. A damaged file is read as text, so nothing it refers to is missed.
    held = links.read_links(path)
    if isinstance(held, LinksFile):
        return set(held.references)
    return set(REFERENCE.findall(path.read_text(encoding="utf-8", errors="replace")))


def references_to(
    short_name: str, folders: list[Path], numbers: frozenset[str] | None = None, skipped: frozenset[Path] = frozenset()
) -> dict[str, list[str]]:
    # A unit file refers by its wikilinks, a links file by its references. Neither is read as a unit, so a faulty file
    # still holds a reference.
    # numbers narrows it to some units of the record; skipped files are the ones being removed with them.
    found: dict[str, list[str]] = {}
    for folder in folders:
        units = [unit_file(folder, number) for number in unit_numbers(folder)]
        for path in sorted([*units, *(folder / LINKS_FOLDER).glob("*.json")]):
            if not path.is_file() or path in skipped:
                continue
            targets = in_file(path, folder.name) if path.parent == folder else referenced(path)
            named = []
            for target in sorted(targets):
                record, _, number = target.partition(":")
                if record == short_name and (numbers is None or number in numbers):
                    named.append(target)
            if named:
                found[f"{folder.name}/{path.relative_to(folder)}"] = named
    return found
