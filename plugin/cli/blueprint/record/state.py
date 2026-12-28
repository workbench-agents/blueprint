from dataclasses import dataclass
from pathlib import Path

from blueprint.record import store
from blueprint.record.model import SYSTEM, RecordFile
from blueprint.shared.described import DescribedEnum
from blueprint.links import store as links
from blueprint.links.model import UnitState
from blueprint.tree import store as tree
from blueprint.unit.store import unit_numbers


class RecordState(DescribedEnum):
    PLANNED = "planned", "Every unit is planned; the record may be incomplete, and validate reports no coverage issue."
    PARTLY_BUILT = "partly_built", "Some units are implemented or verified, and some are not."
    BUILT = "built", "Every unit is verified."

    @property
    def heading(self) -> str:
        return self.value.replace("_", " ")


@dataclass(frozen=True)
class State:
    state: RecordState
    units: dict[UnitState, int]

    def fields(self) -> dict[str, object]:
        return {"state": self.state.value, "unit_states": {state.value: count for state, count in self.units.items()}}


def unit_states(folder: Path) -> list[UnitState]:
    # A unit is planned until its links file says otherwise; a missing or faulty one is for validate to report.
    sound, faulty = links.of_units(folder, unit_numbers(folder))
    return [*(found.state for found in sound.values()), *(UnitState.PLANNED for _ in faulty)]


def is_system(folder: Path) -> bool:
    # A record whose file cannot be read is counted as a component: validate reports the file.
    record = store.read_record(folder, newer_refused=False)
    return isinstance(record, RecordFile) and SYSTEM in record.types


def state_of(folder: Path, system: bool) -> State:
    # A system's own units constrain the components beneath it and mostly no code implements them (D018); its state
    # comes from theirs (D023), so one empty component keeps it from being built.
    components = [found for found in tree.records_under(folder) if not is_system(found)] if system else [folder]
    counts = dict.fromkeys(UnitState, 0)
    states = []
    for component in components:
        own = dict.fromkeys(UnitState, 0)
        for state in unit_states(component):
            own[state] += 1
            counts[state] += 1
        states.append(computed(own))
    return State(combined(states), counts)


def computed(counts: dict[UnitState, int]) -> RecordState:
    # Declared unproven counts as verified (D023) once a links file can say it.
    if counts[UnitState.IMPLEMENTED] + counts[UnitState.VERIFIED] == 0:
        return RecordState.PLANNED
    if counts[UnitState.VERIFIED] == sum(counts.values()):
        return RecordState.BUILT
    return RecordState.PARTLY_BUILT


def combined(states: list[RecordState]) -> RecordState:
    if all(state is RecordState.PLANNED for state in states):
        return RecordState.PLANNED
    if all(state is RecordState.BUILT for state in states):
        return RecordState.BUILT
    return RecordState.PARTLY_BUILT
