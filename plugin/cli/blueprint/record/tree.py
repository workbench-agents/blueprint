from blueprint.unit.model import UnitFile, kind_order


def in_loop(number: str, units: dict[str, UnitFile]) -> bool:
    seen = set()
    current = units[number].of
    while current in units and current not in seen:
        if current == number:
            return True
        seen.add(current)
        current = units[current].of
    return False


def top_level(units: dict[str, UnitFile]) -> list[str]:
    # A unit whose of names no unit here, as after a merge, or leads back to it, which no write checks, is shown at
    # the top with its Of: line, so no unit is ever left out of the text.
    return sorted(
        (number for number, unit in units.items() if unit.of not in units or in_loop(number, units)),
        key=kind_order,
    )


def trees(units: dict[str, UnitFile]) -> dict[str, dict[str, UnitFile]]:
    # Each unit under the top of its tree: a unit with of sits wherever that top is placed.
    tops = top_level(units)
    grouped: dict[str, dict[str, UnitFile]] = {top: {} for top in tops}
    for number, unit in units.items():
        current = number
        while current not in grouped:
            parent = units[current].of
            if parent is None:
                break
            current = parent
        grouped[current][number] = unit
    return grouped
