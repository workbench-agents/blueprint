from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path

from blueprint.links import history
from blueprint.links import store as links
from blueprint.links.impact import HighImpact, impact, level
from blueprint.links.model import LinksFile, Place, UnitState
from blueprint.links.stale import Elsewhere, Kind, PlaceState, Reason, checked
from blueprint.record import state as states
from blueprint.record.faults import repair_hints
from blueprint.shared import repo
from blueprint.shared.args import Usage, parse
from blueprint.shared.command import Command
from blueprint.shared.reply import Partial
from blueprint.tree import store as tree
from blueprint.unit import citations
from blueprint.unit.store import Repair, read_units, unit_file, unit_numbers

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
    return report(repo.repo_root()).reply()


@dataclass(frozen=True)
class Report:
    # What the stale check found, for `links check` and for `sync judge`.
    stale: list[dict[str, object]]
    moved: list[dict[str, object]]
    planned: list[str]
    records: dict[str, object]
    cause: dict[str, object]
    hint: str
    # Why the impact of a unit is high, from what the stale check found of it and from what depends on it.
    impact_of: Callable[[str], list[HighImpact]]

    # The links file of every unit that has one that names code; planned also holds those whose file cannot be read.
    linked: dict[str, LinksFile]
    # Those of the units that are not stale, with each place at the lines its code is at now.
    intact: dict[str, LinksFile]

    def never_linked(self, name: str) -> bool:
        faulty = self.cause.get("faulty_links")
        return name not in self.linked and not (isinstance(faulty, dict) and name in faulty)

    def unreadable(self, name: str) -> bool:
        # Whether the unit's file, or its links file, is there and cannot be read.
        return any(isinstance(found, dict) and name in found for found in self.cause.values())

    def reply(self) -> dict[str, object] | Partial:
        fields: dict[str, object] = {
            "stale": self.stale,
            "moved": self.moved,
            "planned": self.planned,
            "records": self.records,
        }
        return self.answer(fields)

    def answer(self, fields: dict[str, object]) -> dict[str, object] | Partial:
        # The reply of a command computed from the whole tree: partial while a file of it cannot be read.
        return Partial(fields | self.cause, self.hint) if self.cause else fields


def report(root: Path) -> Report:
    wordings: dict[str, str] = {}
    owners: set[str] = set()
    linked: dict[str, tuple[LinksFile, str]] = {}
    cites: dict[str, set[str]] = {}
    planned: list[str] = []
    faulty: dict[str, dict[str, object]] = {}
    repairs: set[Repair] = set()
    faulty_links: dict[str, object] = {}
    with repo.file_errors_refused():
        found = the_records(root)
        for short_name, folder in found.items():
            numbers = unit_numbers(folder)
            units = read_units(folder, numbers)
            wordings |= {f"{short_name}:{number}": unit.wording for number, unit in units.sound.items()}
            owners |= {f"{short_name}:{unit.of}" for unit in units.sound.values() if unit.of is not None}
            # Every unit file counts, as any of them may be one a linked unit cites.
            for number, unit in units.faulty.items():
                repair = units.repair(number)
                repairs.add(repair)
                faulty[f"{short_name}:{number}"] = {
                    "file": unit_file(folder, number).relative_to(root).as_posix(),
                    "problems": unit.problems,
                    "repair": repair.value,
                }
            system = states.is_system(folder)
            sound, broken = links.of_units(folder, links.kept_for(folder, numbers, system))
            for number, problem in broken.items():
                faulty_links[f"{short_name}:{number}"] = {
                    "file": links.links_file(folder, number).relative_to(root).as_posix(),
                    "problems": problem.problems,
                }
                # Counted as planned, as the record's state counts it, and not checked.
                if not system:
                    planned.append(f"{short_name}:{number}")
            for number, unit_links in sound.items():
                if unit_links.state is UnitState.PLANNED:
                    if not system:
                        planned.append(f"{short_name}:{number}")
                else:
                    path = links.links_file(folder, number).relative_to(root).as_posix()
                    linked[f"{short_name}:{number}"] = (unit_links, path)
                    cites[f"{short_name}:{number}"] = citations.in_file(unit_file(folder, number), short_name)
        changes = cache(lambda base: history.changes(root, base))
        stale: list[dict[str, object]] = []
        dirty = cache(lambda: history.dirty(root))
        moved: list[dict[str, object]] = []
        intact: dict[str, LinksFile] = {}
        cited = cache(lambda: citations.citing(root))
        reasons: dict[str, list[Reason]] = {}

        def impact_of(name: str) -> list[HighImpact]:
            return impact(name, reasons.get(name, []), cited(), owners)

        for name, (kept, path) in linked.items():
            shown = checked(
                Elsewhere(root, *searched(root, path, changes)), name, kept, cites[name], wordings, set(faulty)
            )
            if shown["reasons"]:
                reasons[name] = reasons_of(shown)
                shown |= {"impact": level(impact_of(name))}
                stale.append(shown | since(root, found, shown, kept, history.last_written(root, path), dirty()))
                continue
            intact[name] = at_now(kept, shown["places"])
            if gone := elsewhere_now(shown["places"]):
                moved.append({"unit": name, "places": gone})
        stale_count = dict.fromkeys(found, 0)
        for shown in stale:
            stale_count[str(shown["unit"]).partition(":")[0]] += 1
        spread: dict[str, object] = {short_name: spread_of(folder, stale_count) for short_name, folder in found.items()}
    cause: dict[str, object] = {
        key: value for key, value in (("faulty", faulty), ("faulty_links", faulty_links)) if value
    }
    kept_links = {name: kept for name, (kept, _) in linked.items()}
    return Report(
        stale,
        moved,
        sorted(planned),
        spread,
        cause,
        hint(repairs, bool(faulty_links)),
        impact_of,
        kept_links,
        intact,
    )


def reasons_of(shown: dict[str, object]) -> list[Reason]:
    reasons = shown["reasons"]
    return [Reason(reason) for reason in reasons] if isinstance(reasons, list) else []


def elsewhere_now(places: object) -> list[object]:
    # The places of a unit that is not stale whose lines are in another file than its links file says (links:D040).
    return [place for place in places if place["state"] == PlaceState.MOVED] if isinstance(places, list) else []


def at_now(kept: LinksFile, places: object) -> LinksFile:
    # The links with each place that shifted or moved at the lines it is at now. Two that are now at the same lines are
    # one place.
    gone = {
        (place["kind"], place["file"], place["start"], place["end"]): place["now"]
        for place in (places if isinstance(places, list) else [])
        if place["now"] is not None
    }

    def now(kind: Kind, of: list[Place]) -> list[Place]:
        found = [place.model_copy(update=gone.get((kind.value, *place.key), {})) for place in of]
        return list({place.key: place for place in found}.values())

    return kept.model_copy(update={"anchors": now(Kind.ANCHOR, kept.anchors), "proofs": now(Kind.PROOF, kept.proofs)})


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


def searched(
    root: Path, links_path: str, changes: Callable[[str], dict[str, str | None]]
) -> tuple[Callable[[str], str | None], Callable[[], dict[str, Callable[[], list[bytes]]]]]:
    # From the commit that last wrote the unit's links file (links:D008): the name git gives a file of the unit's now,
    # None when it was deleted or there is no such commit to tell from; and the files changed since, each with what it
    # held then.
    @cache
    def base() -> str | None:
        history.check_full_history(root)
        return history.last_written(root, links_path)

    def renamed(file: str) -> str | None:
        return None if (since := base()) is None else changes(since).get(file)

    def changed() -> dict[str, Callable[[], list[bytes]]]:
        if (since := base()) is None:
            return {}
        return {now: partial(history.lines_at, root, since, was) for was, now in changes(since).items() if now}

    return renamed, changed


def hint(repairs: set[Repair], links_faulty: bool) -> str:
    found = repair_hints(repairs, "<short_name>")
    if links_faulty:
        found.append(f"A unit in `faulty_links` was not checked: {links.link_fix('<short_name>', '<number>')}")
    return " ".join(found)


def spread_of(folder: Path, stale_count: dict[str, int]) -> dict[str, object]:
    # Each record's spread of states (links:D020): a system's comes from its components, as its state does, and a
    # record whose file cannot be read counts as a component.
    system = states.is_system(folder)
    below = tree.records_under(folder) if system else []
    return states.state_of(folder, system).fields() | {
        "stale": stale_count[folder.name] + sum(stale_count[found.name] for found in below)
    }


COMMANDS = [
    Command(
        "links",
        "check",
        "Report every unit whose code, tests or cited units changed since it was linked, and why, with each "
        "record's spread of states.",
        check,
    )
]
