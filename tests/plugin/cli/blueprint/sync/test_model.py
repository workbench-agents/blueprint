import pytest
from pydantic import ValidationError

from blueprint.sync.model import Judgement, Verdict, places, verdict_of

ANCHOR = {"file": "a.py", "start": 1, "end": 2}
HOLDS = {"claim": "it holds", "mark": "holds", "anchors": [ANCHOR]}
DIFFERS = {"claim": "it differs", "mark": "differs"}
MEANT = DIFFERS | {"meant": "the commit message says so"}
NOT_BUILT = {"claim": "it is not there", "mark": "not_built"}
NOT_CODE = {"claim": "people do it", "mark": "not_code"}
PROPOSAL = {"statement": "The new wording."}


def judged(*claims: dict, **fields: object) -> Judgement:
    sent = {"unit": "auth:D001", "confidence": "high", "reason": "Read.", "claims": list(claims)} | fields
    return Judgement.model_validate(sent)


@pytest.mark.parametrize(
    ("claims", "proposal", "verdict"),
    [
        ([HOLDS], None, "in_step"),
        ([HOLDS, NOT_CODE], None, "in_step"),
        ([NOT_CODE], None, "not_code"),
        ([HOLDS, NOT_BUILT, NOT_CODE], None, "not_built"),
        ([MEANT, NOT_BUILT, HOLDS], PROPOSAL, "revise"),
        ([DIFFERS, HOLDS], None, "conflict"),
        ([DIFFERS, HOLDS], PROPOSAL, "conflict"),
        # One difference that nothing shows was meant is enough.
        ([MEANT, DIFFERS], PROPOSAL, "conflict"),
    ],
)
def test_the_verdict_follows_from_the_marks_and_from_what_was_meant(claims, proposal, verdict):
    assert verdict_of(judged(*claims, proposal=proposal).claims) is Verdict(verdict)


@pytest.mark.parametrize(
    ("claims", "fields", "problem"),
    [
        ([HOLDS | {"meant": "x"}], {}, "meant is for a claim that differs"),
        ([NOT_BUILT | {"anchors": [ANCHOR]}], {}, "anchors and proofs are for a claim that holds"),
        ([MEANT], {}, "its new wording goes in proposal"),
        ([HOLDS], {"proposal": PROPOSAL}, "it takes no proposal"),
        ([HOLDS | {"anchors": []}], {}, "at least one claim has an anchor"),
        ([], {}, "at least 1 item"),
        ([HOLDS | {"claim": "x" * 161}], {}, "at most 160 characters"),
        ([HOLDS], {"reason": "two\nlines"}, "one visible line"),
        ([HOLDS | {"anchors": [ANCHOR | {"name": "x" * 161}]}], {}, "the name of a place"),
        ([HOLDS], {"unit": "D001"}, "should match pattern"),
        ([HOLDS], {"confidence": "sure"}, "Input should be"),
        ([HOLDS], {"verdict": "in_step"}, "Extra inputs"),
    ],
)
def test_a_judgement_that_does_not_fit_itself_is_refused(claims, fields, problem):
    with pytest.raises(ValidationError, match=problem):
        judged(*claims, **fields)


def test_a_conflict_needs_no_new_wording_also_when_another_difference_was_meant():
    # What the new wording is depends on what the user decides about the conflict.
    assert judged(MEANT, DIFFERS).proposal is None


@pytest.mark.parametrize("claim", [NOT_BUILT, NOT_CODE])
def test_new_wording_is_refused_for_every_verdict_without_a_difference(claim):
    with pytest.raises(ValidationError, match="it takes no proposal"):
        judged(claim, proposal=PROPOSAL)


@pytest.mark.parametrize("claim", [DIFFERS, NOT_CODE])
def test_places_are_refused_for_every_mark_that_does_not_hold(claim):
    with pytest.raises(ValidationError, match="anchors and proofs are for a claim that holds"):
        judged(claim | {"anchors": [ANCHOR]})


def test_a_proof_does_not_stand_in_for_the_anchor_of_a_unit_in_step():
    with pytest.raises(ValidationError, match="at least one claim has an anchor"):
        judged(HOLDS | {"anchors": [], "proofs": [ANCHOR]})


def test_proofs_alone_are_refused_for_a_claim_that_does_not_hold():
    with pytest.raises(ValidationError, match="anchors and proofs are for a claim that holds"):
        judged(NOT_BUILT | {"proofs": [ANCHOR]})


def test_every_text_over_its_limit_is_told_with_the_limit_and_its_length():
    with pytest.raises(ValidationError) as refused:
        judged(HOLDS | {"claim": "x" * 161}, HOLDS | {"anchors": [ANCHOR | {"name": "x" * 170}]}, reason="x" * 301)
    told = str(refused.value)
    for expected in ("160 characters (it has 161)", "160 characters (it has 170)", "300 characters (it has 301)"):
        assert expected in told


def test_what_shows_that_a_difference_was_meant_is_refused_right_over_its_limit():
    with pytest.raises(ValidationError, match="at most 300 characters"):
        judged(DIFFERS | {"meant": "x" * 301}, proposal=PROPOSAL)


def test_each_name_of_a_place_that_is_too_long_is_told_beside_the_other_fields():
    long = [ANCHOR | {"name": "x" * 161}, ANCHOR | {"name": "x" * 170}]
    with pytest.raises(ValidationError) as refused:
        judged(HOLDS | {"mark": "maybe", "anchors": long, "proofs": long[:1]})
    told = [".".join(str(part) for part in error["loc"]) for error in refused.value.errors()]
    assert told == [
        "claims.0.mark",
        "claims.0.anchors.0.name",
        "claims.0.anchors.1.name",
        "claims.0.proofs.0.name",
    ]


def test_a_name_that_is_too_long_is_told_beside_the_other_fields_of_its_place():
    with pytest.raises(ValidationError) as refused:
        judged(HOLDS | {"anchors": [ANCHOR | {"start": 0, "name": "x" * 170}]})
    told = [".".join(str(part) for part in error["loc"]) for error in refused.value.errors()]
    assert told == ["claims.0.anchors.0.start", "claims.0.anchors.0.name"]


def test_a_place_is_named_after_every_claim_it_carries():
    first = HOLDS | {"claim": "one", "anchors": [ANCHOR | {"name": "login"}], "proofs": [ANCHOR]}
    found = places(judged(first, HOLDS | {"claim": "two"}).claims)
    assert [(place.key, place.name) for place in found["anchors"]] == [(("a.py", 1, 2), "login: one; two")]
    assert [place.name for place in found["proofs"]] == ["one"]
