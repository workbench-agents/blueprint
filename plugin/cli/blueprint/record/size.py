from blueprint.unit.model import UnitFile

# A signal, never a refusal (blueprint:D029): record validate knows nothing of it.
SIGNAL = 20
# The rule is a unit of Blueprint's own records, which no other repository holds, so the hint says where it is read.
RULE = "blueprint:D029, https://github.com/workbench-agents/blueprint/blob/main/blueprint/blueprint/D029.json"


def size_fields(units: dict[str, UnitFile]) -> dict[str, object]:
    # A unit under another adds detail, not breadth, so only those without of are counted.
    count = sum(unit.of is None for unit in units.values())
    size: dict[str, object] = {"top_level_units": count, "signal": SIGNAL, "over_signal": count > SIGNAL}
    if count > SIGNAL:
        size["hint"] = (
            f"More than about {SIGNAL} top-level units is a signal that a record's noun is too broad for one record "
            f"(Blueprint's own rule {RULE}). Tell the user: the record is cut into narrower nouns, or the pull request "
            "that leaves it over says why. It is a signal, not a fault: `record validate` does not report it."
        )
    return {"size": size}
