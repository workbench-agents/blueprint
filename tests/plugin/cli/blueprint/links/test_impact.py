import pytest

from blueprint.links.impact import HighImpact, impact
from blueprint.links.stale import Reason


@pytest.mark.parametrize(
    ("name", "reasons", "cited", "owners", "because"),
    [
        ("auth:D001", [Reason.ANCHOR_CHANGED, Reason.UNIT_REVISED, Reason.CITED_UNIT_REVISED], (), (), []),
        ("auth:C001", [Reason.ANCHOR_CHANGED], (), (), ["constraint"]),
        ("auth:D001", [Reason.ANCHOR_LOST], (), (), ["anchor_lost"]),
        ("auth:D001", [Reason.PROOF_LOST], (), (), ["proof_lost"]),
        ("auth:D001", [Reason.PROOF_CHANGED], (), (), ["proof_changed"]),
        ("auth:D001", [Reason.ANCHOR_CHANGED], ("auth:D001",), (), ["cited"]),
        ("auth:D001", [Reason.ANCHOR_CHANGED], (), ("auth:D001",), ["owns"]),
        # A unit of the same number in another record is another unit.
        ("auth:D001", [Reason.ANCHOR_CHANGED], ("pay:D001",), ("pay:D001",), []),
    ],
)
def test_the_impact_is_high_for_each_reason_of_the_closed_list(name, reasons, cited, owners, because):
    assert [why.value for why in impact(name, reasons, cited, owners)] == because


def test_every_reason_that_makes_the_impact_high_is_given():
    unit, reasons = "auth:C001", [Reason.ANCHOR_LOST, Reason.PROOF_LOST, Reason.PROOF_CHANGED]
    assert impact(unit, reasons, (unit,), (unit,)) == list(HighImpact)
