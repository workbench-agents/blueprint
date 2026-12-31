import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FILE, LINKS_FOLDER
from blueprint.outline import store as outlines
from blueprint.outline.model import Outline, place_name
from blueprint.outline.places import applied
from blueprint.record import store
from blueprint.record.coverage import Coverage, cover, misplaced_fix
from blueprint.record.loaded import Loaded
from blueprint.record.model import SHORT_NAME, SHORT_NAME_SHAPE, RecordFile
from blueprint.record.state import RecordState, state_of
from blueprint.record.tree import in_loop
from blueprint.shared.stored import Faulty
from blueprint.unit import citations
from blueprint.unit.model import NUMBER_PATTERN, Kind, UnitFile
from blueprint.unit.store import Units, revise_fix

UNIT_FILE = re.compile(rf"{NUMBER_PATTERN}\.json")
RECORD_FILES = frozenset(
    {store.RECORD_FILE, outlines.OUTLINE_FILE, *(store.counter_file(Path(), kind).name for kind in Kind)}
)
AGAIN = "validate again after the repair"


class IssueKind(StrEnum):
    RECORD_FILE = "record_file"
    OUTLINE = "outline"
    UNIT_FILE = "unit_file"
    COUNTER = "counter"
    REFERENCE = "reference"
    PLACE = "place"
    COVERAGE = "coverage"
    STRUCTURE = "structure"
    LINKS = "links"


@dataclass(frozen=True, kw_only=True)
class Issue:
    file: str | None = None
    unit: str | None = None
    kind: IssueKind
    problem: str
    fix: str
    # Set when the file is damaged, so it cannot be used as written: only here is what it holds returned.
    damaged: Faulty | None = None

    def stored(self) -> dict[str, object]:
        fields = {name: value for name, value in vars(self).items() if value is not None and name != "damaged"}
        return fields if self.damaged is None else fields | {"damaged": True, "content": self.damaged.content}


def unit_file_issues(units: Units, short_name: str) -> list[Issue]:
    return [
        Issue(
            file=f"{number}.json",
            unit=number,
            kind=IssueKind.UNIT_FILE,
            problem=faulty.problems,
            fix=revise_fix(short_name, number, faulty),
            damaged=faulty,
        )
        for number, faulty in units.faulty.items()
    ]


def of_fix(number: str, unit: UnitFile, short_name: str) -> str:
    revise = f"to `blueprint unit revise {short_name} --unit {number}`."
    if unit.kind is not Kind.CONSTRAINT:
        return f"Send all its fields, with of naming another unit or left out, {revise}"
    return (
        f"Send all its fields but topic and section, with of naming the decision it follows from, {revise} If it "
        "follows from none, it is a fact from outside: tell it in the why of each decision it shapes, and remove it."
    )


def of_issues(units: Units, short_name: str) -> list[Issue]:
    found = []
    for number, unit in units.sound.items():
        constraint = unit.kind is Kind.CONSTRAINT
        if unit.of is None:
            if not constraint:
                continue
            problem = "it is missing, and a constraint names the decision it follows from"
        elif unit.of == number:
            problem = f"{number} cannot belong to itself"
        elif unit.of not in units.numbers:
            problem = f"the record has no unit {unit.of}"
        elif in_loop(number, units.sound):
            problem = f"{unit.of} leads back to {number}, so these units belong to each other in a circle"
        elif constraint and Kind(unit.of[0]) is not Kind.DECISION:
            problem = f"{unit.of} is not a decision, and a constraint names the decision it follows from"
        else:
            continue
        found.append(
            Issue(
                file=f"{number}.json",
                unit=number,
                kind=IssueKind.REFERENCE,
                problem=f"of: {problem}.",
                fix=of_fix(number, unit, short_name),
            )
        )
    return found


def citation_issues(record: Loaded) -> list[Issue]:
    lookup = citations.Lookup(record.root, record.short_name, record.numbers)
    found = []
    for number, unit in record.units.sound.items():
        problems = citations.problems(unit.model_dump(include={"title", "statement", "why"}), number, lookup)
        if problems:
            found.append(
                Issue(
                    file=f"{number}.json",
                    unit=number,
                    kind=IssueKind.REFERENCE,
                    problem=f"Its links: {'; '.join(problems)}.",
                    fix=f"Send all its fields, with each link named corrected or removed, to "
                    f"`blueprint unit revise {record.short_name} --unit {number}`. A link is {citations.SHAPE}.",
                )
            )
    return found


def place_issues(coverage: Coverage, short_name: str) -> list[Issue]:
    return [
        Issue(
            file=f"{number}.json",
            unit=number,
            kind=IssueKind.PLACE,
            problem=item.problem.text,
            fix=misplaced_fix(short_name, number, item.problem),
        )
        for number, item in coverage.misplaced.items()
    ]


def coverage_issues(coverage: Coverage, short_name: str) -> list[Issue]:
    return [
        Issue(
            kind=IssueKind.COVERAGE,
            problem=f"No unit covers {place_name(topic, section)}, which the record's types require.",
            fix=f"Add a unit there with `blueprint unit create {short_name} --kind <letter>`, or mark it not "
            f"applicable with `blueprint outline revise {short_name}`.",
        )
        for topic, section in coverage.missing()
    ]


def outline_issues(record: Loaded) -> list[Issue]:
    short_name = record.short_name
    outline = record.outline
    if not isinstance(outline, Outline):
        # Without the outline a unit may only seem misplaced and a place only seem uncovered (record-validate:D004).
        return [
            Issue(
                file=outlines.OUTLINE_FILE,
                kind=IssueKind.OUTLINE,
                problem=outline.problems,
                fix=f"{outlines.fix(short_name)} The units' places and the coverage were not checked; {AGAIN}.",
                damaged=outline,
            )
        ]
    coverage = cover(applied(record.types, outline), record.units.sound)
    found = place_issues(coverage, short_name)
    # A planned record may be incomplete (record-validate:D014).
    planned = state_of(record).state is RecordState.PLANNED
    return found + ([] if planned else coverage_issues(coverage, short_name))


def unwanted_links(number: str, why: str) -> Issue:
    return Issue(
        file=links.relative(number),
        unit=number,
        kind=IssueKind.LINKS,
        problem=f"{links.relative(number)} has no unit to belong to: {why}.",
        fix="Tell the user to remove it with `git rm`.",
    )


def damaged_links(number: str, short_name: str, found: Faulty) -> Issue:
    return Issue(
        file=links.relative(number),
        unit=number,
        kind=IssueKind.LINKS,
        problem=found.problems,
        fix=links.link_fix(short_name, number),
        damaged=found,
    )


def stray_in_links(name: str) -> Issue:
    return Issue(
        file=f"{LINKS_FOLDER}/{name}",
        kind=IssueKind.LINKS,
        problem=f"{name} is not a links file: {LINKS_FOLDER} holds only files named after a unit, as in "
        "D003.links.json.",
        fix=f"Tell the user to move it out of {LINKS_FOLDER} or remove it.",
    )


def links_issues(record: Loaded) -> list[Issue]:
    # A links file belongs to a decision or a constraint of the record (links:D013). A unit whose own file is damaged is
    # repaired first, and its unit_file issue says how.
    kept = [number for number in links.links_numbers(record.folder) if number not in record.units.faulty]
    found: list[Issue] = []
    for number in kept:
        if number not in record.numbers:
            found.append(unwanted_links(number, f"the record has no unit {number}"))
        elif not links.is_linked(number):
            found.append(unwanted_links(number, f"{number} is a rejected approach, which no code implements"))
        else:
            read = record.links_file(number)
            if isinstance(read, Faulty):
                found.append(damaged_links(number, record.short_name, read))
    hidden = record.folder / LINKS_FOLDER
    if hidden.is_dir():
        found += [
            stray_in_links(path.name)
            for path in sorted(hidden.iterdir())
            if not (LINKS_FILE.fullmatch(path.name) and path.is_file()) and not path.name.startswith(".")
        ]
    return found


def counter_issues(record: Loaded) -> list[Issue]:
    return [
        Issue(
            file=store.counter_file(record.folder, kind).name,
            kind=IssueKind.COUNTER,
            problem=fault.problem,
            fix=fault.fix,
        )
        for kind, fault in record.counter_faults.items()
    ]


def record_issues(record: Loaded) -> list[Issue]:
    stored = record.stored
    if not isinstance(stored, RecordFile):
        return [
            Issue(
                file=store.RECORD_FILE,
                kind=IssueKind.RECORD_FILE,
                problem=stored.problem,
                fix=f"{stored.fix} {outlines.OUTLINE_FILE}, the units' places, the coverage "
                f"and whether the record may hold records were not checked; {AGAIN}.",
            ),
            *counter_issues(record),
        ]
    return counter_issues(record) + outline_issues(record)


def issues_of(record: Loaded) -> list[Issue]:
    # Every fault of the record as it stands on disk; the tree found the folder, so its record.json is a file.
    short_name = record.short_name
    if not SHORT_NAME.fullmatch(short_name):
        return [
            Issue(
                kind=IssueKind.RECORD_FILE,
                problem=f"The folder {short_name!r} holds a {store.RECORD_FILE}, but its name is not a short name.",
                fix=f"Tell the user to rename the folder, and short_name in its {store.RECORD_FILE} with it: "
                f"a short name is {SHORT_NAME_SHAPE}. Nothing else in its files was checked; {AGAIN}.",
            )
        ]
    return [
        *record_issues(record),
        *unit_file_issues(record.units, short_name),
        *of_issues(record.units, short_name),
        *citation_issues(record),
        *links_issues(record),
    ]
