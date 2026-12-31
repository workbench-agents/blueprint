from collections.abc import Collection

from blueprint.links.stale import Reason
from blueprint.shared.described import DescribedEnum
from blueprint.unit.model import Kind


class HighImpact(DescribedEnum):
    # Why a wrong judgement of a unit would cost much or spread (sync:D007), each a fact read from the files.
    CONSTRAINT = "constraint", "The unit is a constraint."
    CITED = "cited", "Other units cite it."
    OWNS = "owns", "Other units belong to it."
    ANCHOR_LOST = "anchor_lost", "The file of an anchor is gone, and its lines are nowhere."
    PROOF_LOST = "proof_lost", "The file of a proof is gone, and its lines are nowhere."
    PROOF_CHANGED = "proof_changed", "A test that proves it was edited."


# What a unit is, or what depends on it, and not what became of its places.
OF_THE_UNIT = frozenset({HighImpact.CONSTRAINT, HighImpact.CITED, HighImpact.OWNS})

BY_REASON = {
    Reason.ANCHOR_LOST: HighImpact.ANCHOR_LOST,
    Reason.PROOF_LOST: HighImpact.PROOF_LOST,
    Reason.PROOF_CHANGED: HighImpact.PROOF_CHANGED,
}


def impact(name: str, reasons: Collection[Reason], cited: Collection[str], owners: Collection[str]) -> list[HighImpact]:
    # Empty when the impact is low. cited and owners name every unit that another one cites, or belongs to.
    found = {BY_REASON[reason] for reason in reasons if reason in BY_REASON}
    if name.partition(":")[2].startswith(Kind.CONSTRAINT):
        found.add(HighImpact.CONSTRAINT)
    if name in cited:
        found.add(HighImpact.CITED)
    if name in owners:
        found.add(HighImpact.OWNS)
    return [why for why in HighImpact if why in found]


def level(because: list[HighImpact]) -> dict[str, object]:
    # As a reply shows it.
    return {"level": "high" if because else "low", "because": [why.value for why in because]}
