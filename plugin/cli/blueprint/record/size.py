from blueprint.unit.model import UnitFile

# A signal, never a refusal (blueprint:D029): record validate knows nothing of it.
SIGNAL = 20


def size_fields(units: dict[str, UnitFile]) -> dict[str, object]:
    # A unit under another adds detail, not breadth, so only those without of are counted.
    count = sum(unit.of is None for unit in units.values())
    size: dict[str, object] = {"top_level_units": count, "signal": SIGNAL, "over_signal": count > SIGNAL}
    if count > SIGNAL:
        size["hint"] = (
            f"More than about {SIGNAL} top-level units is a signal that a record's noun is too broad for one record "
            "(the rule blueprint:D029, in Blueprint's own records). Tell the user: the record is cut into narrower "
            "nouns, or the pull request that leaves it over says why. It is not a fault, and the record stays valid."
        )
    return {"size": size}
