from itertools import starmap

from blueprint.outline.model import place_name
from blueprint.record.coverage import Coverage
from blueprint.record.model import RecordFile
from blueprint.record.state import RecordState
from blueprint.record.tree import top_level
from blueprint.unit.model import UnitFile, kind_order

INDENT = "  "


def title_line(unit: UnitFile, depth: int) -> str:
    return f"{INDENT * depth}{unit.id} {unit.title}"


def unit_lines(unit: UnitFile, depth: int, show_of: bool) -> list[str]:
    inner = INDENT * (depth + 1)
    lines = [title_line(unit, depth), f"{inner}{unit.statement}", f"{inner}Why: {unit.why}"]
    if show_of and unit.of is not None:
        lines.append(f"{inner}Of: {unit.of}")
    return lines


def tree(units: dict[str, UnitFile], titles: bool) -> list[list[str]]:
    tops = top_level(units)
    children: dict[str, list[str]] = {}
    for number in sorted(units, key=kind_order):
        parent = units[number].of
        if number not in tops and parent is not None:
            children.setdefault(parent, []).append(number)
    ordered: list[tuple[UnitFile, int]] = []
    # A stack, not a call per level: a chain of units may be deeper than Python lets calls nest.
    waiting = [(number, 0) for number in reversed(tops)]
    while waiting:
        number, depth = waiting.pop()
        ordered.append((units[number], depth))
        waiting.extend((child, depth + 1) for child in reversed(children.get(number, [])))
    if titles:
        return [list(starmap(title_line, ordered))]
    return [unit_lines(unit, depth, show_of=depth == 0) for unit, depth in ordered]


def gaps(coverage: Coverage) -> list[list[str]]:
    blocks = []
    missing = coverage.missing()
    if missing:
        blocks.append([f"Missing: {', '.join(starmap(place_name, missing))}"])
    marks = coverage.places.marks
    marked = [place for place in coverage.places.order() if place in marks]
    if marked:
        blocks.append(["Not applicable:", *(f"{INDENT}{place_name(*place)}: {marks[place]}" for place in marked)])
    return blocks


def outline_blocks(coverage: Coverage, titles: bool) -> list[list[str]]:
    blocks: list[list[str]] = []
    for (topic, section), units in coverage.placed.items():
        heading = f"Topic: {topic}" if section is None else f"Section: {place_name(topic, section)}"
        blocks += [[heading], *tree(units, titles)]
    if coverage.loose:
        blocks += [["No topic"], *tree(coverage.loose, titles)]
    misplaced = {number: unit for item in coverage.misplaced.values() for number, unit in item.units.items()}
    if misplaced:
        blocks += [["Misplaced: their place is not in the outline"], *tree(misplaced, titles)]
    return blocks


def joined(record: RecordFile, state: RecordState | None, blocks: list[list[str]]) -> str:
    heading = f"{record.short_name}: {record.name}" + ("" if state is None else f" ({state.heading})")
    return "\n\n".join(["\n".join(block) for block in [[heading], *blocks]])


def flat_text(record: RecordFile, units: dict[str, UnitFile], titles: bool) -> str:
    if titles:
        return joined(record, None, [[title_line(unit, 0) for unit in units.values()]])
    return joined(record, None, [unit_lines(unit, 0, show_of=True) for unit in units.values()])


def outline_text(record: RecordFile, state: RecordState, coverage: Coverage, titles: bool) -> str:
    # The gaps come first, so neither the user nor the agent walks the tree to find one.
    return joined(record, state, gaps(coverage) + outline_blocks(coverage, titles))
