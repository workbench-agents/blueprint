import json
import re
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FOLDER
from blueprint.record.model import SHORT_NAME_PATTERN
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree
from blueprint.tree.store import RECORDS_FOLDER
from blueprint.unit.citations import in_file
from blueprint.unit.model import NUMBER_PATTERN
from blueprint.unit.store import unit_file, unit_numbers


REFERENCE = re.compile(rf"(?<![a-z0-9-]){SHORT_NAME_PATTERN.strip('^$')}:{NUMBER_PATTERN}(?![0-9])")


def referenced(path: Path) -> set[str]:
    # The units a links file refers to: the keys of its references. Its other texts, such as the name of a place, may
    # mention a unit without relying on it. A file too damaged to have references is read as text.
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        held = json.loads(text)["references"].keys()
    except (ValueError, RecursionError, TypeError, KeyError, AttributeError):
        return set(REFERENCE.findall(text))
    return set(held)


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


def referred_to(short_name: str, referring: dict[str, list[str]]) -> RefusalError:
    listed = "; ".join(f"{path} names {', '.join(units)}" for path, units in referring.items())
    hint = (
        "Revise each of those units so it no longer names them, then remove the record. When a unit of it was "
        "replaced, the lesson goes in a rejected approach of the record that replaces it."
    )
    if any(f"/{LINKS_FOLDER}/" in path for path in referring):
        hint += links.RELINK
    return RefusalError(
        ErrorCode.NOT_ALLOWED_NOW, f"Other records still refer to units of {short_name!r}: {listed}.", hint
    )


def is_top(root: Path, folder: Path) -> bool:
    # The only record directly in the records folder. A record beside it is misplaced, and may be removed.
    beside = [found for found in tree.records_under(root / RECORDS_FOLDER) if found.parent == folder.parent]
    return folder.parent == root / RECORDS_FOLDER and beside == [folder]


def remove(root: Path, short_name: str) -> Path:
    # The caller holds the lock of the root, as record create does, so no record is created beneath it meanwhile.
    folder = tree.find(root, short_name)
    if is_top(root, folder):
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"{short_name!r} is the top record of the tree, in {folder}; every other record sits beneath it.",
            "Tell the user that the top record is not removed through Blueprint.",
        )
    inside = tree.records_under(folder)
    if inside:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The record in {folder} holds other records: {', '.join(found.name for found in inside)}.",
            "Remove each of them first with `blueprint record remove <short_name>`, or move it elsewhere, "
            "so that one call never removes more than one record.",
        )
    others = [found for named in tree.records(root).values() for found in named if found != folder]
    referring = references_to(short_name, others)
    if referring:
        raise referred_to(short_name, referring)
    # The record's own lock, which unit create, unit revise and outline revise take, so none writes into it now.
    with repo.locked(folder):
        changed = repo.uncommitted(root, [folder])
        if changed:
            raise RefusalError(
                ErrorCode.NOT_ALLOWED_NOW,
                f"The record in {folder} has files git does not hold yet: {', '.join(changed)}.",
                repo.COMMIT_FIRST,
            )
        repo.discard([folder])
    return folder
