from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LinksFile
from blueprint.outline.model import Outline
from blueprint.outline.store import outline_file, read_outline
from blueprint.record.faults import refusal, refuse_damaged
from blueprint.record.model import SYSTEM, RecordFile
from blueprint.record.store import Fault, counter_faults, read_counter, read_record
from blueprint.shared.stored import Faulty
from blueprint.topics.model import TypeName
from blueprint.tree import store as tree
from blueprint.unit.model import Kind, UnitFile
from blueprint.unit.store import Units, read_unit, unit_file, unit_numbers

# The records as one command reads them: each file once, when it is first asked for, so a damaged one stops only a
# command that needs it. A command that locks a record asks for nothing of it before it holds the lock.


@dataclass(frozen=True)
class Links:
    # The links of the units that were linked, and the links files that cannot be read.
    sound: dict[str, LinksFile]
    faulty: dict[str, Faulty]


@dataclass(frozen=True, eq=False)
class Records:
    root: Path
    seen: dict[Path, "Loaded"] = field(default_factory=dict, init=False, repr=False)

    def at(self, folder: Path) -> "Loaded":
        if folder not in self.seen:
            self.seen[folder] = Loaded(self, folder)
        return self.seen[folder]

    def find(self, short_name: str) -> "Loaded":
        return self.at(tree.find(self.root, short_name))

    def all(self) -> list["Loaded"]:
        # Every record of the tree, those that share a name among them.
        return [self.at(folder) for named in tree.records(self.root).values() for folder in named]

    def by_name(self) -> dict[str, "Loaded"]:
        return {short_name: self.at(folder) for short_name, folder in tree.by_name(self.root).items()}


@dataclass(frozen=True, eq=False)
class Loaded:
    records: Records
    folder: Path
    read_units: dict[str, UnitFile | Faulty] = field(default_factory=dict, init=False, repr=False)
    read_links: dict[str, LinksFile | Faulty] = field(default_factory=dict, init=False, repr=False)

    @property
    def root(self) -> Path:
        return self.records.root

    @property
    def short_name(self) -> str:
        return self.folder.name

    @cached_property
    def numbers(self) -> list[str]:
        return unit_numbers(self.folder)

    @cached_property
    def stored(self) -> RecordFile | Fault:
        return read_record(self.folder)

    @cached_property
    def counters(self) -> dict[Kind, int | Fault]:
        # The units are listed before the counters are read: a unit's counter is saved before its file is written, so
        # a unit created meanwhile can never be seen with the counter from before it.
        _ = self.numbers
        return {kind: read_counter(self.folder, kind) for kind in Kind}

    @property
    def counter_faults(self) -> dict[Kind, Fault]:
        return counter_faults(self.folder, self.counters, self.numbers)

    def next_number(self, kind: Kind) -> int:
        number = self.counters[kind]
        if isinstance(number, Fault):
            raise number.refusal()
        return number

    @property
    def types(self) -> list[TypeName]:
        if isinstance(self.stored, Fault):
            raise self.stored.refusal()
        return self.stored.types

    @cached_property
    def record(self) -> RecordFile:
        # The record, or the refusal of one that cannot be used.
        if isinstance(self.stored, Fault):
            raise self.stored.refusal()
        for fault in self.counter_faults.values():
            raise fault.refusal()
        return self.stored

    @property
    def is_system(self) -> bool:
        # Only validate, which goes on over a record.json that cannot be used, asks this of one. It says no there.
        return isinstance(self.stored, RecordFile) and SYSTEM in self.stored.types

    @cached_property
    def beneath(self) -> list["Loaded"]:
        return [self.records.at(folder) for folder in tree.records_under(self.folder)]

    def unit(self, number: str) -> UnitFile | Faulty:
        if number not in self.read_units:
            self.read_units[number] = read_unit(unit_file(self.folder, number))
        return self.read_units[number]

    def units_of(self, numbers: Iterable[str]) -> Units:
        found = {number: self.unit(number) for number in numbers}
        return Units(
            {number: unit for number, unit in found.items() if isinstance(unit, UnitFile)},
            {number: unit for number, unit in found.items() if isinstance(unit, Faulty)},
        )

    @property
    def units(self) -> Units:
        return self.units_of(self.numbers)

    @cached_property
    def linked(self) -> list[str]:
        return [number for number in links.links_numbers(self.folder) if links.is_linked(number)]

    def links_file(self, number: str) -> LinksFile | Faulty:
        if number not in self.read_links:
            self.read_links[number] = links.read_links(links.links_file(self.folder, number))
        return self.read_links[number]

    def links_of(self, numbers: Iterable[str]) -> Links:
        wanted = set(numbers)
        found = {number: self.links_file(number) for number in self.linked if number in wanted}
        return Links(
            {number: held for number, held in found.items() if isinstance(held, LinksFile)},
            {number: held for number, held in found.items() if isinstance(held, Faulty)},
        )

    @property
    def links(self) -> Links:
        return self.links_of(self.numbers)

    @cached_property
    def outline(self) -> Outline | Faulty:
        return read_outline(self.folder, self.types)

    def sound_outline(self, damaged: dict[str, list[Path]]) -> Outline:
        # The outline, or the refusal that names it and the other damaged files the caller found.
        if isinstance(self.outline, Faulty):
            # Named first, as it is repaired first: a unit's place is checked against it.
            files = [outline_file(self.folder), *damaged.get(self.short_name, [])]
            raise refusal(self.root, damaged | {self.short_name: files})
        refuse_damaged(self.root, damaged)
        return self.outline

    def damaged_units(self, units: Units) -> list[Path]:
        return [unit_file(self.folder, number) for number in units.faulty]

    def damaged_links(self, held: Links) -> list[Path]:
        return [links.links_file(self.folder, number) for number in held.faulty]
