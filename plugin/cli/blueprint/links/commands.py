from collections.abc import Callable
from functools import cache
from pathlib import Path

from blueprint.cli.args import Usage, parse
from blueprint.cli.command import Command
from blueprint.cli.reply import Partial
from blueprint.links import history
from blueprint.links import store as links
from blueprint.links.model import LinksFile, UnitState
from blueprint.links.stale import stale_unit
from blueprint.record import state as states
from blueprint.record import store as records
from blueprint.record.model import RecordFile
from blueprint.shared import repo
from blueprint.tree import store as tree
from blueprint.unit.store import Repair, by_hand_fix, read_units, revise_fix, unit_file, unit_numbers

CHECK = Usage("blueprint links check")


def the_records(root: Path) -> dict[str, Path]:
    found = tree.records(root)
    for short_name, folders in found.items():
        if len(folders) > 1:
            # Refused as a command that takes the record refuses it: a unit's name would be ambiguous.
            tree.find(root, short_name)
    return {short_name: folders[0] for short_name, folders in found.items()}


def check(args: list[str]) -> dict[str, object] | Partial:
    parse(args, CHECK)
    root = repo.repo_root()
    ids: dict[str, str] = {}
    linked: dict[str, tuple[LinksFile, str]] = {}
    planned: list[str] = []
    faulty: dict[str, dict[str, object]] = {}
    faulty_links: dict[str, object] = {}
    with repo.file_errors_refused():
        found = the_records(root)
        for short_name, folder in found.items():
            numbers = unit_numbers(folder)
            units = read_units(folder, numbers)
            ids |= {f"{short_name}:{number}": unit.id for number, unit in units.sound.items()}
            # Every unit file counts, as any of them may be one a linked unit cites.
            for number, unit in units.faulty.items():
                faulty[f"{short_name}:{number}"] = {
                    "file": unit_file(folder, number).relative_to(root).as_posix(),
                    "problems": unit.problems,
                    "repair": units.repair(number).value,
                }
            if states.is_system(folder):
                continue
            sound, broken = links.of_units(folder, numbers)
            for number, problem in broken.items():
                faulty_links[f"{short_name}:{number}"] = {
                    "file": links.links_file(folder, number).relative_to(root).as_posix(),
                    "problems": problem.problems,
                }
                # Counted as planned, as the record's state counts it, and not checked.
                planned.append(f"{short_name}:{number}")
            for number, unit_links in sound.items():
                if unit_links.state is UnitState.PLANNED:
                    planned.append(f"{short_name}:{number}")
                else:
                    path = links.links_file(folder, number).relative_to(root).as_posix()
                    linked[f"{short_name}:{number}"] = (unit_links, path)
        changes = cache(lambda base: history.changes(root, base))
        stale = []
        dirty = cache(lambda: history.dirty(root))
        for name, (kept, path) in linked.items():
            shown = stale_unit(root, renamer(root, path, changes), name, kept, ids, set(faulty))
            if shown is not None:
                stale.append(shown | since(root, found, shown, kept, history.last_written(root, path), dirty()))
        stale_count = dict.fromkeys(found, 0)
        for shown in stale:
            stale_count[str(shown["unit"]).partition(":")[0]] += 1
        spread = {short_name: spread_of(folder, stale_count) for short_name, folder in found.items()}
    fields: dict[str, object] = {"stale": stale, "planned": sorted(planned), "records": spread}
    cause = {key: value for key, value in (("faulty", faulty), ("faulty_links", faulty_links)) if value}
    return Partial(fields | cause, hint(faulty, bool(faulty_links))) if cause else fields


def since(
    root: Path,
    found: dict[str, Path],
    shown: dict[str, object],
    kept: LinksFile,
    baseline: str | None,
    dirty: set[str],
) -> dict[str, object]:
    # Where to look for what made the unit stale (links:D021): its baseline, from which `git log` names the commits,
    # and those of its files the working tree or the index has otherwise than HEAD, for a change not committed yet.
    files = {place.file for place in [*kept.anchors, *kept.proofs]}
    places = shown["places"]
    if isinstance(places, list):
        files |= {now["file"] for place in places if isinstance(now := place["now"], dict)}
    for name in [str(shown["unit"]), *kept.references]:
        short_name, _, number = name.partition(":")
        if short_name in found:
            files.add(unit_file(found[short_name], number).relative_to(root).as_posix())
    return {"baseline": baseline, "uncommitted": sorted(files & dirty)}


def renamer(
    root: Path, links_path: str, changes: Callable[[str], dict[str, str | None]]
) -> Callable[[str], str | None]:
    # The name git gives a file of the unit's now, from the commit that last wrote its links file (links:D008); None
    # when it was deleted, or there is no such commit to tell from.
    def renamed(file: str) -> str | None:
        history.check_full_history(root)
        base = history.last_written(root, links_path)
        return None if base is None else changes(base).get(file)

    return renamed


def hint(faulty: dict[str, dict[str, object]], links_faulty: bool) -> str:
    # One sentence for each kind of repair, as the other commands give it (shared/faults.py).
    found = []
    repairs = {unit["repair"] for unit in faulty.values()}
    if Repair.REVISE in repairs:
        found.append(f"A unit in `faulty` with repair `{Repair.REVISE}`: {revise_fix('<short_name>', '<number>')}")
    if Repair.BY_HAND in repairs:
        found.append(f"A unit in `faulty` with repair `{Repair.BY_HAND}`: {by_hand_fix('<number>')}")
    if links_faulty:
        found.append(f"A unit in `faulty_links` was not checked: {links.link_fix('<short_name>', '<number>')}")
    return " ".join(found)


def spread_of(folder: Path, stale_count: dict[str, int]) -> dict[str, object]:
    # Each record's spread of states (links:D020): a system's comes from its components, as its state does, and a
    # record whose file cannot be read counts as a component.
    record = records.read_record(folder, newer_refused=False)
    if isinstance(record, RecordFile):
        counted = states.state_of(folder, record)
    else:
        counts = dict.fromkeys(UnitState, 0)
        for found in states.unit_states(folder):
            counts[found] += 1
        counted = states.State(states.computed(counts), counts)
    below = tree.records_under(folder) if states.is_system(folder) else []
    return counted.fields() | {"stale": stale_count[folder.name] + sum(stale_count[found.name] for found in below)}


COMMANDS = [
    Command(
        "links",
        "check",
        "Report every unit whose code, tests or cited units changed since it was linked, and why, with each "
        "record's spread of states.",
        check,
    )
]
