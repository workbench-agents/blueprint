from dataclasses import dataclass

from blueprint.links import store as links
from blueprint.links.model import UnitState
from blueprint.record.loaded import Loaded
from blueprint.shared.described import DescribedEnum


class RecordState(DescribedEnum):
    PLANNED = "planned", "Every unit is planned; the record may be incomplete, and validate reports no coverage issue."
    PARTLY_BUILT = "partly_built", "Some units are implemented or verified, and some are not."
    BUILT = "built", "Every unit is verified."

    @property
    def heading(self) -> str:
        return self.value.replace("_", " ")


# Told with a system's state, which else reads as that of its own units.
OF_COMPONENTS = "The components beneath it. Its own units are not counted: `links check` names those never linked."


@dataclass(frozen=True)
class State:
    state: RecordState
    units: dict[UnitState, int]
    of_components: bool

    def fields(self) -> dict[str, object]:
        fields = {"state": self.state.value, "unit_states": {state.value: count for state, count in self.units.items()}}
        return fields | ({"state_of": OF_COMPONENTS} if self.of_components else {})


def unit_states(record: Loaded) -> list[UnitState]:
    linked = record.links.sound
    unlinked = links.planned(record.numbers, linked, system=False)
    return [*(found.state for found in linked.values()), *(UnitState.PLANNED for _ in unlinked)]


def components(record: Loaded) -> list[Loaded]:
    # The records a record's state is computed from.
    return [found for found in record.beneath if not found.is_system] if record.is_system else [record]


def state_of(record: Loaded) -> State:
    # A system's own units constrain the components beneath it and mostly no code implements them (D018); its state
    # comes from theirs (D023), so one empty component keeps it from being built.
    counts = dict.fromkeys(UnitState, 0)
    states = []
    for component in components(record):
        own = dict.fromkeys(UnitState, 0)
        for state in unit_states(component):
            own[state] += 1
            counts[state] += 1
        states.append(computed(own))
    return State(combined(states), counts, of_components=record.is_system)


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
