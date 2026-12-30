from pathlib import Path

from blueprint.links import history
from blueprint.links import store as links
from blueprint.links.code import located
from blueprint.links.impact import level
from blueprint.links.report import Report, links_path, report
from blueprint.links.stale import PlaceState, Traced
from blueprint.record import state as states
from blueprint.record.faults import damaged_units, refuse_damaged
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree
from blueprint.unit.store import read_units, unit_file, unit_numbers

CHECK = Usage("blueprint links check")
SHOW = Usage("blueprint links show <file>", positional="file")


def check(args: list[str]) -> dict[str, object]:
    parse(args, CHECK)
    root = repo.repo_root()
    found = report(root)
    with repo.file_errors_refused():
        dirty = history.dirty(root) if found.stale else set()
        return {
            "stale": [stale_unit(root, found, name, dirty) for name in found.stale],
            "moved": [
                {"unit": name, "places": [told(place) for place in places]} for name, places in found.moved.items()
            ],
            "planned": found.planned,
            "records": {short_name: spread(found, short_name) for short_name in found.records},
        }


def stale_unit(root: Path, found: Report, name: str, dirty: set[str]) -> dict[str, object]:
    # What changed (links:D033), and where to look for what made it so (links:D021): the baseline, from which `git log`
    # names the commits, and those of the unit's files the working tree or the index has otherwise than HEAD, for a
    # change not committed yet.
    kept = found.linked[name]
    unit = found.stale[name]
    files = {place.file for place in [*kept.anchors, *kept.proofs]}
    files |= {place.now.file for place in unit.places if place.now is not None}
    for of in [name, *kept.references]:
        short_name, _, number = of.partition(":")
        if short_name in found.records:
            files.add(unit_file(found.records[short_name], number).relative_to(root).as_posix())
    short_name, _, number = name.partition(":")
    baseline = history.last_written(root, links_path(root, found.records[short_name], number))
    cited = [{"unit": of, "gone": gone} for of, gone in unit.cited.items()]
    return (
        {"unit": name, "state": kept.state.value}
        | ({"cited": cited} if cited else {})
        | {
            "reasons": [reason.value for reason in unit.reasons],
            "places": [
                told(place) | where_it_was(root, baseline, place)
                for place in unit.places
                if place.state is not PlaceState.INTACT
            ],
            "impact": level(found.impact_of(name)),
            "baseline": baseline,
            "uncommitted": sorted(files & dirty),
        }
    )


def told(found: Traced) -> dict[str, object]:
    place = found.place.model_dump(include={"file", "name"}, exclude_none=True)
    now = None if found.now is None else found.now.at
    return {"kind": found.kind.value} | place | {"state": found.state.value, "now": now}


def where_it_was(root: Path, baseline: str | None, found: Traced) -> dict[str, object]:
    # The lines a place that changed or was lost had at the baseline, where the agent reads what they said; None when
    # the file did not hold them there either, as after a squash merge.
    if found.now is not None:
        return {}
    held = None if baseline is None else history.lines_at(root, baseline, found.place.file)
    was = located(held, found.place, found.place.file)
    return {"was": None if was is None else {"start": was.start, "end": was.end}}


def spread(found: Report, short_name: str) -> dict[str, object]:
    # A record's spread of states (links:D020): a system's comes from its components, as its state does, and a record
    # whose file cannot be read counts as a component.
    folder = found.records[short_name]
    system = states.is_system(folder)
    counted = {short_name, *(below.name for below in tree.records_under(folder))} if system else {short_name}
    stale = sum(name.partition(":")[0] in counted for name in found.stale)
    return states.state_of(folder, system).fields() | {"stale": stale}


def show(args: list[str]) -> dict[str, object]:
    file = checked_path(parse(args, SHOW).positional)
    root = repo.repo_root()
    shown: list[dict[str, object]] = []
    damaged: dict[str, list[Path]] = {}
    with repo.file_errors_refused():
        for short_name, folder in tree.by_name(root).items():
            sound, broken = links.of_units(folder, unit_numbers(folder))
            carried_out = [number for number, kept in sound.items() if any(file == at.file for at in kept.anchors)]
            units = read_units(folder, carried_out)
            damaged[short_name] = damaged_units(folder, units) + [links.links_file(folder, of) for of in broken]
            shown += [
                {"unit": f"{short_name}:{number}", "title": unit.title, "statement": unit.statement}
                for number, unit in units.sound.items()
            ]
        refuse_damaged(root, damaged)
    return {"file": file, "units": shown}


def checked_path(file: str) -> str:
    # As a links file writes it (links:D015): the file named any other way would be taken for one with no units.
    if any(part in {"", ".", ".."} for part in file.split("/")):
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{file!r} is not a path from the repository root.",
            "Name the file by its path from the repository root, with /, as in src/login.py.",
        )
    return file


COMMANDS = [
    Command(
        "links",
        "check",
        "Report every unit whose code, tests or cited units changed since it was linked, and why, with each "
        "record's spread of states.",
        check,
    ),
    Command(
        "links",
        "show",
        "Return the units linked to code in one file, named by its path from the repository root, each with its title "
        "and statement.",
        show,
    ),
]
