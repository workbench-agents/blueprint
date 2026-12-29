from dataclasses import dataclass

from blueprint.outline.places import PlaceProblem, Places
from blueprint.record.tree import trees
from blueprint.topics.model import Topic
from blueprint.unit.model import UnitFile, kind_order

type Place = tuple[Topic, str | None]


@dataclass(frozen=True)
class Misplaced:
    problem: PlaceProblem
    units: dict[str, UnitFile]


@dataclass(frozen=True)
class Coverage:
    places: Places
    # Every place that holds units, in the order of the outline; in each, the units of its trees.
    placed: dict[Place, dict[str, UnitFile]]
    loose: dict[str, UnitFile]
    misplaced: dict[str, Misplaced]

    def numbers(self, topic: Topic, section: str | None) -> list[str]:
        return list(self.placed.get((topic, section), {}))

    def marking(self, topic: Topic, section: str | None) -> dict[str, str]:
        reason = self.places.marks.get((topic, section))
        return {} if reason is None else {"not_applicable": reason}

    def outline(self) -> list[dict[str, object]]:
        return [
            {
                "topic": topic.value,
                "description": topic.about,
                "units": self.numbers(topic, None),
                "sections": [
                    {
                        "section": slot.name,
                        "description": slot.description,
                        "required": slot.required,
                        "units": self.numbers(topic, slot.name),
                    }
                    | self.marking(topic, slot.name)
                    for slot in slots
                ],
            }
            | self.marking(topic, None)
            for topic, slots in self.places.topics.items()
        ]

    def missing(self) -> list[Place]:
        # One unit anywhere under a topic covers it; a required section needs a unit of its own.
        found: list[Place] = []
        for topic, slots in self.places.topics.items():
            if self.places.marked(topic, None) is None and not any(place[0] == topic for place in self.placed):
                found.append((topic, None))
            found.extend(
                (topic, slot.name)
                for slot in slots
                if slot.required
                and self.places.marked(topic, slot.name) is None
                and (topic, slot.name) not in self.placed
            )
        return found

    def outline_fields(self) -> dict[str, object]:
        return {
            "outline": self.outline(),
            "missing": [
                {"topic": topic.value} | ({} if section is None else {"section": section})
                for topic, section in self.missing()
            ],
        }

    def misplaced_fields(self, short_name: str) -> dict[str, object]:
        if not self.misplaced:
            return {}
        return {
            "misplaced": {
                number: {
                    "problem": unit.problem.text,
                    "fix": misplaced_fix(short_name, number, unit.problem),
                }
                for number, unit in self.misplaced.items()
            }
        }


def misplaced_fix(short_name: str, number: str, problem: PlaceProblem) -> str:
    fix = (
        f"It covers nothing. Send all its fields, with a topic and a section the record allows or neither, "
        f"to `blueprint unit revise {short_name} --unit {number}`"
    )
    if problem.outline_change is None:
        return f"{fix}."
    return f"{fix}; or {problem.outline_change} with `blueprint outline revise {short_name}`."


def in_order(units: dict[str, UnitFile]) -> dict[str, UnitFile]:
    return {number: units[number] for number in sorted(units, key=kind_order)}


def cover(places: Places, units: dict[str, UnitFile]) -> Coverage:
    placed: dict[Place, dict[str, UnitFile]] = {}
    loose: dict[str, UnitFile] = {}
    misplaced: dict[str, Misplaced] = {}
    for top, members in trees(units).items():
        unit = units[top]
        if unit.topic is None:
            loose |= members
            continue
        problem = places.problem(unit.topic, unit.section)
        if problem is None:
            placed.setdefault((unit.topic, unit.section), {}).update(members)
        else:
            misplaced[top] = Misplaced(problem, members)
    return Coverage(
        places,
        {place: in_order(placed[place]) for place in places.order() if place in placed},
        in_order(loose),
        misplaced,
    )
