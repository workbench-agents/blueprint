from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path

from blueprint.links import history
from blueprint.links import store as links
from blueprint.links.code import Located, content_of
from blueprint.links.impact import HighImpact, impact
from blueprint.links.model import LinksFile, Place
from blueprint.links.stale import Checked, Elsewhere, Kind, PlaceState, Traced, checked
from blueprint.record.faults import refuse_damaged
from blueprint.record.loaded import Loaded, Records
from blueprint.unit import citations

# The stale check of every record. A unit is named with its record, as in auth:D003.


@dataclass(frozen=True)
class InStep:
    # A unit that is not stale: its links, each place under the file its code is in now, and where that code is.
    links: LinksFile
    anchors: list[Located]
    proofs: list[Located]


@dataclass(frozen=True)
class Report:
    records: dict[str, Loaded]
    # The links file of every unit that has one that names code: each unit is stale or intact.
    linked: dict[str, LinksFile]
    stale: dict[str, Checked]
    intact: dict[str, InStep]
    # Of those, the places whose lines are in another file than the links file says (links:D040).
    moved: dict[str, list[Traced]]
    planned: list[str]
    # The decisions and constraints of the systems that have no link, most of which need none (links:D042).
    system_unlinked: list[str]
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
    return report_of(Records(root))


def report_of(tree: Records) -> Report:
    root = tree.root
    wordings: dict[str, str] = {}
    owners: set[str] = set()
    cites: dict[str, set[str]] = {}
    linked: dict[str, LinksFile] = {}
    paths: dict[str, str] = {}
    planned: list[str] = []
    damaged: dict[str, list[Path]] = {}
    records = tree.by_name()
    for record in records.values():
        _ = record.types  # refused when record.json cannot be used: it says which units are counted (fault:D002)
    for short_name, record in records.items():
        folder, numbers, units, held = record.folder, record.numbers, record.units, record.links
        wordings |= {f"{short_name}:{number}": unit.wording for number, unit in units.sound.items()}
        owners |= {f"{short_name}:{unit.of}" for unit in units.sound.values() if unit.of is not None}
        cites |= {f"{short_name}:{of}": citations.by_unit(record, of) for of in numbers}
        linked |= {f"{short_name}:{number}": kept for number, kept in held.sound.items()}
        paths |= {f"{short_name}:{number}": links_path(root, folder, number) for number in held.sound}
        unlinked = links.planned(numbers, held.sound, system=record.is_system)
        planned += [f"{short_name}:{number}" for number in unlinked]
        # Every unit file counts, as any of them may be one a linked unit cites.
        damaged[short_name] = record.damaged_units(units) + record.damaged_links(held)
    refuse_damaged(root, damaged)
    content = cache(partial(content_of, root))
    changes = cache(partial(history.changes, root))
    found = {
        name: checked(Elsewhere(root, paths[name], content, changes), name, kept, cites[name], wordings)
        for name, kept in linked.items()
    }
    in_step = {name: unit.places for name, unit in found.items() if not unit.reasons}
    gone = {name: [place for place in places if place.state is PlaceState.MOVED] for name, places in in_step.items()}
    return Report(
        records=records,
        linked=linked,
        stale={name: unit for name, unit in found.items() if unit.reasons},
        intact={name: at_now(linked[name], places) for name, places in in_step.items()},
        moved={name: places for name, places in gone.items() if places},
        planned=sorted(planned),
        system_unlinked=system_unlinked(records),
        cited=set().union(*cites.values()),
        owners=owners,
    )


def system_unlinked(records: dict[str, Loaded]) -> list[str]:
    return sorted(
        f"{short_name}:{number}"
        for short_name, record in records.items()
        if record.is_system
        for number in links.planned(record.numbers, record.links.sound, system=False)
    )


def at_now(kept: LinksFile, places: list[Traced]) -> InStep:
    # Two places whose lines are now the same are one.
    def of(kind: Kind) -> list[Located]:
        found = [one.now for one in places if one.kind is kind and one.now is not None]
        return list({(now.file, now.start, now.end): now for now in found}.values())

    def stored(found: list[Located]) -> list[Place]:
        return [now.place.model_copy(update={"file": now.file}) for now in found]

    anchors, proofs = of(Kind.ANCHOR), of(Kind.PROOF)
    links = kept.model_copy(update={"anchors": stored(anchors), "proofs": stored(proofs)})
    return InStep(links, anchors, proofs)
