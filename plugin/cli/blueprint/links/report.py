from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path

from blueprint.links import history
from blueprint.links import store as links
from blueprint.links.impact import HighImpact, impact
from blueprint.links.model import LinksFile, Place
from blueprint.links.stale import Checked, Elsewhere, Kind, PlaceState, Strayed, checked
from blueprint.record import state as states
from blueprint.record.faults import damaged_units, refuse_damaged
from blueprint.shared import repo
from blueprint.tree import store as tree
from blueprint.unit import citations
from blueprint.unit.store import read_units, unit_file, unit_numbers

# The stale check of every record. A unit is named with its record, as in auth:D003.


@dataclass(frozen=True)
class Report:
    records: dict[str, Path]
    # The links file of every unit that has one that names code: each unit is stale or intact.
    linked: dict[str, LinksFile]
    stale: dict[str, Checked]
    # The links of the units that are not stale, with each place at the lines its code is at now.
    intact: dict[str, LinksFile]
    # Of those, the places whose lines are in another file than the links file says (links:D040).
    moved: dict[str, list[Strayed]]
    planned: list[str]
    # Every unit that another one cites, or belongs to.
    cited: set[str]
    owners: set[str]

    def never_linked(self, name: str) -> bool:
        return name not in self.linked

    def impact_of(self, name: str) -> list[HighImpact]:
        # Why the impact of a unit is high, from what was found of it and from what depends on it.
        reasons = self.stale[name].reasons if name in self.stale else []
        return impact(name, reasons, self.cited, self.owners)


def links_path(root: Path, folder: Path, number: str) -> str:
    return links.links_file(folder, number).relative_to(root).as_posix()


def report(root: Path) -> Report:
    wordings: dict[str, str] = {}
    owners: set[str] = set()
    cites: dict[str, set[str]] = {}
    linked: dict[str, LinksFile] = {}
    paths: dict[str, str] = {}
    planned: list[str] = []
    damaged: dict[str, list[Path]] = {}
    with repo.file_errors_refused():
        records = tree.by_name(root)
        for short_name, folder in records.items():
            numbers = unit_numbers(folder)
            units = read_units(folder, numbers)
            wordings |= {f"{short_name}:{number}": unit.wording for number, unit in units.sound.items()}
            owners |= {f"{short_name}:{unit.of}" for unit in units.sound.values() if unit.of is not None}
            cites |= {f"{short_name}:{of}": citations.in_file(unit_file(folder, of), short_name) for of in numbers}
            sound, broken = links.of_units(folder, numbers)
            linked |= {f"{short_name}:{number}": kept for number, kept in sound.items()}
            paths |= {f"{short_name}:{number}": links_path(root, folder, number) for number in sound}
            unlinked = links.planned(numbers, sound, system=states.is_system(folder))
            planned += [f"{short_name}:{number}" for number in unlinked]
            # Every unit file counts, as any of them may be one a linked unit cites.
            damaged[short_name] = damaged_units(folder, units) + [links.links_file(folder, of) for of in broken]
        refuse_damaged(root, damaged)
        changes = cache(partial(history.changes, root))
        found = {
            name: checked(Elsewhere(root, paths[name], changes), name, kept, cites[name], wordings)
            for name, kept in linked.items()
        }
    in_step = {name: unit.strayed for name, unit in found.items() if not unit.reasons}
    gone = {name: [place for place in places if place.state is PlaceState.MOVED] for name, places in in_step.items()}
    return Report(
        records=records,
        linked=linked,
        stale={name: unit for name, unit in found.items() if unit.reasons},
        intact={name: at_now(linked[name], places) for name, places in in_step.items()},
        moved={name: places for name, places in gone.items() if places},
        planned=sorted(planned),
        cited=set().union(*cites.values()),
        owners=owners,
    )


def at_now(kept: LinksFile, strayed: list[Strayed]) -> LinksFile:
    # The links with each place that shifted or moved at the lines it is at now. Two that are now at the same lines are
    # one place.
    gone = {(found.kind, found.place.key): found.now for found in strayed if found.now is not None}

    def now(kind: Kind, places: list[Place]) -> list[Place]:
        found: dict[tuple[str, int, int], Place] = {}
        for place in places:
            file, start, end = key = gone.get((kind, place.key), place.key)
            found[key] = place.model_copy(update={"file": file, "start": start, "end": end})
        return list(found.values())

    return kept.model_copy(update={"anchors": now(Kind.ANCHOR, kept.anchors), "proofs": now(Kind.PROOF, kept.proofs)})
