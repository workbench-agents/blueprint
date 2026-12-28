import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FILE, LINKS_FOLDER, LinksFile, UnitState
from blueprint.outline import store as outlines
from blueprint.outline.model import Outline, place_name
from blueprint.record import store
from blueprint.record.coverage import Coverage, cover, misplaced_fix
from blueprint.record.model import SHORT_NAME, SHORT_NAME_SHAPE, SYSTEM, RecordFile
from blueprint.record.state import RecordState, state_of
from blueprint.record.tree import in_loop
from blueprint.unit import citations
from blueprint.unit.model import NUMBER_PATTERN
from blueprint.unit.store import Units, read_units, unit_numbers

UNIT_FILE_IN_ANY_CASE = re.compile(rf"({NUMBER_PATTERN})\.json", re.IGNORECASE)
RECORD_FILES = frozenset({store.RECORD_FILE, outlines.OUTLINE_FILE})
AGAIN = "validate again after the repair"


class IssueKind(StrEnum):
    RECORD_FILE = "record_file"
    OUTLINE = "outline"
    UNIT_FILE = "unit_file"
    FILE_NAME = "file_name"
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

    def stored(self) -> dict[str, object]:
        return {name: value for name, value in asdict(self).items() if value is not None}


def unit_file_issues(units: Units, short_name: str) -> list[Issue]:
    return [
        Issue(
            file=f"{number}.json",
            unit=number,
            kind=IssueKind.UNIT_FILE,
            problem=faulty.problems,
            fix=units.fix(short_name, number),
        )
        for number, faulty in units.faulty.items()
    ]


def unit_name_issue(name: str, number: str) -> Issue:
    return Issue(
        file=name,
        kind=IssueKind.FILE_NAME,
        problem=f"{name} differs from the unit file name {number}.json only in case: it is not listed "
        f"as a unit, and where the filesystem ignores case, a unit created as {number} overwrites it.",
        fix=f"Tell the user to rename it to {number}.json with `git mv`, or to remove it if it is no unit.",
    )


def record_name_issue(name: str, meant: str) -> Issue:
    return Issue(
        file=name,
        kind=IssueKind.FILE_NAME,
        problem=f"{name} differs from {meant} only in case: where the filesystem ignores case it is read as "
        f"{meant}, and where it does not, it is not.",
        fix=f"Tell the user to rename it to {meant} with `git mv`.",
    )


def file_name_issues(folder: Path) -> list[Issue]:
    found = []
    for path in sorted(folder.iterdir()):
        if not path.is_file():
            continue
        meant = path.name.lower()
        match = UNIT_FILE_IN_ANY_CASE.fullmatch(path.name)
        if meant in RECORD_FILES and path.name != meant:
            found.append(record_name_issue(path.name, meant))
        elif match is not None and path.name != f"{match[1].upper()}.json":
            found.append(unit_name_issue(path.name, match[1].upper()))
    return found


def of_issues(units: Units, short_name: str) -> list[Issue]:
    found = []
    for number, unit in units.sound.items():
        if unit.of is None:
            continue
        if unit.of == number:
            problem = f"{number} cannot belong to itself"
        elif unit.of not in units.numbers:
            problem = f"the record has no unit {unit.of}"
        elif in_loop(number, units.sound):
            problem = f"{unit.of} leads back to {number}, so these units belong to each other in a circle"
        else:
            continue
        found.append(
            Issue(
                file=f"{number}.json",
                unit=number,
                kind=IssueKind.REFERENCE,
                problem=f"of: {problem}.",
                fix=f"Send all its fields, with of naming another unit or left out, "
                f"to `blueprint unit revise {short_name} --unit {number}`.",
            )
        )
    return found


def citation_issues(root: Path, units: Units, short_name: str) -> list[Issue]:
    lookup = citations.Lookup(root, short_name, units.numbers)
    found = []
    for number, unit in units.sound.items():
        problems = citations.problems(unit.model_dump(include={"title", "statement", "why"}), number, lookup)
        if problems:
            found.append(
                Issue(
                    file=f"{number}.json",
                    unit=number,
                    kind=IssueKind.REFERENCE,
                    problem=f"Its links: {'; '.join(problems)}.",
                    fix=f"Send all its fields, with each link named corrected or removed, to "
                    f"`blueprint unit revise {short_name} --unit {number}`. A link is {citations.SHAPE}.",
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
            fix=misplaced_fix(short_name, number, item.problem, outline_faulty=False),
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


def outline_issues(record: RecordFile, units: Units, folder: Path) -> list[Issue]:
    short_name = record.short_name
    outline = outlines.read_outline(folder, record.types)
    if not isinstance(outline, Outline):
        # Without the outline a unit may only seem misplaced and a place only seem uncovered (record-validate:D004).
        return [
            Issue(
                file=outlines.OUTLINE_FILE,
                kind=IssueKind.OUTLINE,
                problem=outline.problems,
                fix=f"{outlines.fix(short_name)} The units' places and the coverage were not checked; {AGAIN}.",
            )
        ]
    coverage = cover(outlines.places_of(outline, record.types), units.sound)
    found = place_issues(coverage, short_name)
    # A planned record may be incomplete (record-validate:D014).
    planned = state_of(folder, SYSTEM in record.types).state is RecordState.PLANNED
    return found + ([] if planned else coverage_issues(coverage, short_name))


def missing_links(number: str, short_name: str) -> Issue:
    return Issue(
        file=links.relative(number),
        unit=number,
        kind=IssueKind.LINKS,
        problem=f"{number} has no links file, which every decision and constraint of a component record has.",
        fix=f"`blueprint record show {short_name} --unit {number}` returns the unit. Send its fields, all but id, "
        f"to `blueprint unit create {short_name} --kind {number[0]}`: a create that repeats a unit writes the links "
        "file it lacks.",
    )


def unwanted_links(number: str, why: str) -> Issue:
    return Issue(
        file=links.relative(number),
        unit=number,
        kind=IssueKind.LINKS,
        problem=f"{links.relative(number)} has no unit to belong to: {why}.",
        fix="Tell the user to remove it with `git rm`.",
    )


def faulty_links(number: str, short_name: str, problems: str) -> Issue:
    return Issue(
        file=links.relative(number),
        unit=number,
        kind=IssueKind.LINKS,
        problem=problems,
        fix=links.link_fix(short_name, number),
    )


def stray_in_links(name: str) -> Issue:
    return Issue(
        file=f"{LINKS_FOLDER}/{name}",
        kind=IssueKind.LINKS,
        problem=f"{name} is not a links file: {LINKS_FOLDER} holds only files named after a unit, as in "
        "D003.links.json.",
        fix=f"Tell the user to move it out of {LINKS_FOLDER} or remove it.",
    )


def links_issues(folder: Path, record: RecordFile, units: Units) -> list[Issue]:
    # Every decision and constraint of a component record has its links file, and every links file its unit
    # (links:D013); a system's unit has one only when it was linked. A unit whose own file is faulty is repaired first,
    # and its unit_file issue says how.
    system = SYSTEM in record.types
    kept = [number for number in links.links_numbers(folder) if number not in units.faulty]
    present = units.numbers
    found = [
        missing_links(number, folder.name)
        for number in units.sound
        if not system and links.is_linked(number) and number not in kept
    ]
    for number in kept:
        if number not in present:
            found.append(unwanted_links(number, f"the record has no unit {number}"))
        elif not links.is_linked(number):
            found.append(unwanted_links(number, f"{number} is a rejected approach, which no code implements"))
        else:
            read = links.read_links(links.links_file(folder, number))
            if not isinstance(read, LinksFile):
                found.append(faulty_links(number, folder.name, read.problems))
            elif system and read.state is UnitState.PLANNED:
                found.append(unwanted_links(number, "a system's unit has one only once it is linked"))
    hidden = folder / LINKS_FOLDER
    if hidden.is_dir():
        found += [
            stray_in_links(path.name)
            for path in sorted(hidden.iterdir())
            if not (LINKS_FILE.fullmatch(path.name) and path.is_file()) and not path.name.startswith(".")
        ]
    return found


def record_issues(folder: Path, record: RecordFile | store.Fault, present: list[str], units: Units) -> list[Issue]:
    if not isinstance(record, RecordFile):
        # Whether the record is a system decides which units have links files, so they wait for it too.
        return [
            Issue(
                file=store.RECORD_FILE,
                kind=IssueKind.RECORD_FILE,
                problem=record.problem,
                fix=f"{record.fix} The counters, {outlines.OUTLINE_FILE}, the units' places, the coverage, the "
                f"links files and whether the record may hold records were not checked; {AGAIN}.",
            )
        ]
    counters = [
        Issue(file=store.RECORD_FILE, kind=IssueKind.COUNTER, problem=fault.problem, fix=fault.fix)
        for fault in store.counter_faults(record, present, folder / store.RECORD_FILE)
    ]
    return counters + outline_issues(record, units, folder)


def issues_of(root: Path, folder: Path) -> list[Issue]:
    # Every fault of the record as it stands on disk; the tree found the folder, so its record.json is a file.
    short_name = folder.name
    if not SHORT_NAME.fullmatch(short_name):
        return [
            Issue(
                kind=IssueKind.RECORD_FILE,
                problem=f"The folder {short_name!r} holds a {store.RECORD_FILE}, but its name is not a short name.",
                fix=f"Tell the user to rename the folder, and short_name in its {store.RECORD_FILE} with it: "
                f"a short name is {SHORT_NAME_SHAPE}. Nothing else in its files was checked; {AGAIN}.",
            )
        ]
    # Listed before the record file is read, as when a record is loaded.
    present = unit_numbers(folder)
    units = read_units(folder, present)
    record = store.read_record(folder)
    return [
        *record_issues(folder, record, present, units),
        *unit_file_issues(units, short_name),
        *file_name_issues(folder),
        *of_issues(units, short_name),
        *citation_issues(root, units, short_name),
        *(links_issues(folder, record, units) if isinstance(record, RecordFile) else []),
    ]
