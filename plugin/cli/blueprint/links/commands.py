from pathlib import Path

from blueprint.links import history
from blueprint.links.code import located
from blueprint.links.impact import level
from blueprint.links.model import from_the_root
from blueprint.links.report import Report, links_path, report
from blueprint.links.stale import PlaceState, Traced
from blueprint.record import state as states
from blueprint.record.faults import refuse_damaged
from blueprint.record.loaded import Records
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.unit.store import unit_file

CHECK = Usage("blueprint links check")
SHOW = Usage("blueprint links show <file>", positional="file")


def check(args: list[str]) -> dict[str, object]:
    parse(args, CHECK)
    root = repo.repo_root()
    found = report(root)
    dirty = history.dirty(root) if found.stale else set()
    return {
        "stale": [stale_unit(root, found, name, dirty) for name in found.stale],
        "moved": [{"unit": name, "places": [told(place) for place in places]} for name, places in found.moved.items()],
        "planned": found.planned,
        "system_unlinked": found.system_unlinked,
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
            files.add(unit_file(found.records[short_name].folder, number).relative_to(root).as_posix())
        else:
            # A record that is gone has no folder in the tree: its deleted file is among those that differ.
            files |= {path for path in dirty if path.endswith(f"/{short_name}/{number}.json")}
    short_name, _, number = name.partition(":")
    history.check_full_history(root)  # a unit stale by its wording alone was not checked for it yet
    baseline = history.last_written(root, links_path(root, found.records[short_name].folder, number))
    if baseline is not None and any(not (root / file).exists() for file in files):
        # A file renamed since has its new name too, also when the linked lines were edited and so not found in it.
        files |= {now for was, now in history.changes(root, baseline).items() if was in files and now is not None}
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
    # A record's spread of states (links:D020): a system's comes from its components, as its state does.
    record = found.records[short_name]
    counted = {short_name, *(below.short_name for below in record.beneath)} if record.is_system else {short_name}
    stale = sum(name.partition(":")[0] in counted for name in found.stale)
    return states.state_of(record).fields() | {"stale": stale}


def show(args: list[str]) -> dict[str, object]:
    file = checked_path(parse(args, SHOW).positional)
    root = repo.repo_root()
    shown: list[dict[str, object]] = []
    damaged: dict[str, list[Path]] = {}
    for short_name, record in Records(root).by_name().items():
        held = record.links
        carried_out = [number for number, kept in held.sound.items() if any(file == at.file for at in kept.anchors)]
        units = record.units_of(carried_out)
        damaged[short_name] = record.damaged_units(units) + record.damaged_links(held)
        shown += [
            {"unit": f"{short_name}:{number}", "title": unit.title, "statement": unit.statement}
            for number, unit in units.sound.items()
        ]
    refuse_damaged(root, damaged)
    return {"file": file, "units": shown}


def checked_path(file: str) -> str:
    # As a links file writes it (links:D015): the file named any other way would be taken for one with no units.
    try:
        return from_the_root(file)
    except ValueError as error:
        raise RefusalError(
            ErrorCode.INVALID_INPUT,
            f"{file!r} is not a path from the repository root.",
            "Name the file by its path from the repository root, with /, as in src/login.py.",
        ) from error


COMMANDS = [
    Command(
        "links",
        "check",
        "Report every unit whose code, tests or cited units changed since it was linked, and why, with the units "
        "never linked and each record's spread of states.",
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
